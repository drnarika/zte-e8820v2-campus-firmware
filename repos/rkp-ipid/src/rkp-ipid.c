// SPDX-License-Identifier: GPL-2.0-only
/*
 * Based on CHN-beta/rkp-ipid (Haonan Chen), adapted with SMP-safe atomic
 * sequencing and post-SNAT hook priority for Linux 5.4 / MT7621AT.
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
#include <linux/version.h>
#include <net/checksum.h>

MODULE_AUTHOR("Haonan Chen; ZTE E8820V2 Campus Firmware Maintainers");
MODULE_DESCRIPTION("Modify IPv4 IP-ID on marked outbound packets for anti-NAT-detection");
MODULE_LICENSE("GPL");

static u32 mark_capture = 0x10;
module_param(mark_capture, uint, 0444);
MODULE_PARM_DESC(mark_capture, "Packet fwmark bitmask to trigger IP-ID rewrite (default 0x10)");

static u32 mark_random = 0x20;
module_param(mark_random, uint, 0444);
MODULE_PARM_DESC(mark_random, "Additional fwmark bitmask for random IP-ID (default 0x20)");

static struct nf_hook_ops nfho;
static atomic_t id_next;

static unsigned int rkp_ipid_hook(void *priv, struct sk_buff *skb,
				  const struct nf_hook_state *state)
{
	struct iphdr *iph;
	u16 new_id;

	if (!(skb->mark & mark_capture))
		return NF_ACCEPT;

	iph = ip_hdr(skb);
	if (unlikely(!iph || iph->version != 4 || iph->ihl < 5))
		return NF_ACCEPT;

	if (skb_ensure_writable(skb, skb_network_offset(skb) + iph->ihl * 4))
		return NF_ACCEPT;

	iph = ip_hdr(skb);

	if (skb->mark & mark_random) {
		get_random_bytes(&new_id, sizeof(new_id));
		iph->id = new_id;
	} else {
		new_id = (u16)atomic_inc_return(&id_next);
		iph->id = htons(new_id);
	}

	iph->check = 0;
	iph->check = ip_fast_csum((unsigned char *)iph, iph->ihl);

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

	pr_info("rkp-ipid: loaded (mark_capture=0x%x, mark_random=0x%x)\n",
		mark_capture, mark_random);
	return 0;
}

static void __exit rkp_ipid_exit(void)
{
	nf_unregister_net_hook(&init_net, &nfho);
	pr_info("rkp-ipid: unloaded\n");
}

module_init(rkp_ipid_init);
module_exit(rkp_ipid_exit);
