// SPDX-License-Identifier: GPL-2.0-only
/*
 * Based on CHN-beta/rkp-ipid (Haonan Chen), extended for Linux 5.4 / MT7621AT:
 *   1. SMP-safe atomic IPv4 IP-ID sequencing / randomization (fwmark 0x10 / 0x30)
 *   2. In-place TCP Timestamp (RFC 7323 Kind=8 Len=10) option stripping with
 *      exact incremental TCP checksum update (fwmark 0x40)
 */
#include <linux/atomic.h>
#include <linux/ip.h>
#include <linux/kernel.h>
#include <linux/kmod.h>
#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/netdevice.h>
#include <linux/netfilter.h>
#include <linux/netfilter_ipv4.h>
#include <linux/random.h>
#include <linux/string.h>
#include <linux/tcp.h>
#include <linux/version.h>
#include <net/checksum.h>
#include <net/ip.h>
#include <net/tcp.h>

MODULE_AUTHOR("Haonan Chen; ZTE E8820V2 Campus Firmware Maintainers");
MODULE_DESCRIPTION("Modify IPv4 IP-ID and strip TCP Timestamp option on marked outbound packets");
MODULE_LICENSE("GPL");

static u32 mark_capture = 0x10;
module_param(mark_capture, uint, 0444);
MODULE_PARM_DESC(mark_capture, "Packet fwmark bitmask to trigger IP-ID rewrite (default 0x10)");

static u32 mark_random = 0x20;
module_param(mark_random, uint, 0444);
MODULE_PARM_DESC(mark_random, "Additional fwmark bitmask for random IP-ID (default 0x20)");

static u32 mark_strip_ts = 0x40;
module_param(mark_strip_ts, uint, 0444);
MODULE_PARM_DESC(mark_strip_ts, "Packet fwmark bitmask to strip TCP Timestamp option (default 0x40)");

static struct nf_hook_ops nfho;
static atomic_t id_next;

static void strip_tcp_timestamp(struct sk_buff *skb, unsigned int ip_hlen)
{
	unsigned int nh_off = skb_network_offset(skb);
	unsigned int tcp_off = nh_off + ip_hlen;
	struct tcphdr *tcph;
	unsigned int tcp_hlen, opt_len, i, p;
	u8 orig_opts[40];
	u8 *raw;
	bool modified = false;

	if (skb->len < tcp_off + sizeof(struct tcphdr))
		return;

	if (!pskb_may_pull(skb, tcp_off + sizeof(struct tcphdr)))
		return;

	tcph = (struct tcphdr *)(skb->data + tcp_off);
	tcp_hlen = tcph->doff * 4;
	if (tcp_hlen <= sizeof(struct tcphdr) || tcp_hlen > 60)
		return;

	if (skb->len < tcp_off + tcp_hlen)
		return;

	if (skb_ensure_writable(skb, tcp_off + tcp_hlen))
		return;

	tcph = (struct tcphdr *)(skb->data + tcp_off);
	raw = (u8 *)tcph;
	opt_len = tcp_hlen - sizeof(struct tcphdr);
	memcpy(orig_opts, raw + sizeof(struct tcphdr), opt_len);

	for (i = sizeof(struct tcphdr); i < tcp_hlen; ) {
		u8 kind = raw[i];
		u8 len;

		if (kind == TCPOPT_EOL)
			break;
		if (kind == TCPOPT_NOP) {
			i++;
			continue;
		}
		if (i + 1 >= tcp_hlen)
			break;
		len = raw[i + 1];
		if (len < 2 || i + len > tcp_hlen)
			break;

		if (kind == TCPOPT_TIMESTAMP && len == TCPOLEN_TIMESTAMP) {
			memset(raw + i, TCPOPT_NOP, TCPOLEN_TIMESTAMP);
			modified = true;
		}
		i += len;
	}

	if (!modified)
		return;

	/* tcp_hlen is always a multiple of 4, so opt_len is always even (multiple of 4) */
	for (p = 0; p + 1 < opt_len; p += 2) {
		__be16 old_w, new_w;

		memcpy(&old_w, orig_opts + p, sizeof(old_w));
		memcpy(&new_w, raw + sizeof(struct tcphdr) + p, sizeof(new_w));
		if (old_w != new_w)
			inet_proto_csum_replace2(&tcph->check, skb, old_w, new_w, false);
	}
}

static unsigned int rkp_ipid_hook(void *priv, struct sk_buff *skb,
				  const struct nf_hook_state *state)
{
	struct iphdr *iph;
	u32 mark = skb->mark;
	bool do_ipid = (mark & mark_capture) != 0;
	bool do_strip_ts = (mark & mark_strip_ts) != 0;
	u16 new_id;

	if (!do_ipid && !do_strip_ts)
		return NF_ACCEPT;

	iph = ip_hdr(skb);
	if (unlikely(!iph || iph->version != 4 || iph->ihl < 5))
		return NF_ACCEPT;

	/* Strip TCP Timestamp option first (may linearize/reallocate skb head) */
	if (do_strip_ts &&
	    iph->protocol == IPPROTO_TCP &&
	    !(iph->frag_off & htons(IP_OFFSET))) {
		strip_tcp_timestamp(skb, iph->ihl * 4);
		iph = ip_hdr(skb);
		if (unlikely(!iph || iph->version != 4 || iph->ihl < 5))
			return NF_ACCEPT;
	}

	if (do_ipid) {
		if (skb_ensure_writable(skb, skb_network_offset(skb) + iph->ihl * 4))
			return NF_ACCEPT;

		iph = ip_hdr(skb);
		if (mark & mark_random) {
			get_random_bytes(&new_id, sizeof(new_id));
			iph->id = new_id;
		} else {
			new_id = (u16)atomic_inc_return(&id_next);
			iph->id = htons(new_id);
		}

		iph->check = 0;
		iph->check = ip_fast_csum((unsigned char *)iph, iph->ihl);
	}

	return NF_ACCEPT;
}

static int __init rkp_ipid_init(void)
{
	u16 seed = 0;
	int ret;

	get_random_bytes(&seed, sizeof(seed));
	atomic_set(&id_next, seed);

	nfho.hook = rkp_ipid_hook;
	nfho.pf = NFPROTO_IPV4;
	nfho.hooknum = NF_INET_POST_ROUTING;
	nfho.priority = NF_IP_PRI_NAT_SRC + 1;

	ret = nf_register_net_hook(&init_net, &nfho);
	if (ret) {
		pr_err("rkp-ipid: nf_register_net_hook failed: %d\n", ret);
		return ret;
	}

	pr_info("rkp-ipid: loaded (mark_capture=0x%x, mark_random=0x%x, mark_strip_ts=0x%x)\n",
		mark_capture, mark_random, mark_strip_ts);
	return 0;
}

static void __exit rkp_ipid_exit(void)
{
	nf_unregister_net_hook(&init_net, &nfho);
	pr_info("rkp-ipid: unloaded\n");
}

module_init(rkp_ipid_init);
module_exit(rkp_ipid_exit);
