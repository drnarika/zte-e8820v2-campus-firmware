include $(TOPDIR)/rules.mk

PKG_NAME:=ttl-guard
PKG_VERSION:=1.1.0
PKG_RELEASE:=1
PKG_ARCH:=all
PKG_LICENSE:=MIT

include $(INCLUDE_DIR)/package.mk

define Package/ttl-guard
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Firewall
  TITLE:=Campus network TTL/IPID guard, terminal spoofing, Guest Wi-Fi & 64MB ops helpers
  DEPENDS:=+iptables +iptables-mod-ipopt +iptables-mod-conntrack-extra +iptables-mod-extra
endef

define Package/ttl-guard/description
  Applies idempotent iptables rules for TTL normalization, IP-ID fwmark tagging (for kmod-rkp-ipid),
  traceroute/probe blocking, QUIC/multicast leak blocking, DNS/NTP hijacking, portal isolation,
  WAN hostname/MAC spoofing, isolated Guest Wi-Fi, 64MB memory watchdog, and redacted diagnostics.
endef

define Package/ttl-guard/conffiles
/etc/config/ttl_guard
endef

define Build/Compile
endef

define Package/ttl-guard/install
	$(INSTALL_DIR) $(1)/etc/config $(1)/etc/init.d $(1)/etc/uci-defaults $(1)/usr/lib/ttl-guard
	$(INSTALL_CONF) ./files/etc/config/ttl_guard $(1)/etc/config/ttl_guard
	$(INSTALL_BIN) ./files/etc/init.d/ttl-guard $(1)/etc/init.d/ttl-guard
	$(INSTALL_BIN) ./files/etc/uci-defaults/95-ttl-guard-fw $(1)/etc/uci-defaults/95-ttl-guard-fw
	$(INSTALL_BIN) ./files/usr/lib/ttl-guard/apply.sh $(1)/usr/lib/ttl-guard/apply.sh
	$(INSTALL_BIN) ./files/usr/lib/ttl-guard/spoof.sh $(1)/usr/lib/ttl-guard/spoof.sh
	$(INSTALL_BIN) ./files/usr/lib/ttl-guard/guest_wifi.sh $(1)/usr/lib/ttl-guard/guest_wifi.sh
	$(INSTALL_BIN) ./files/usr/lib/ttl-guard/watchdog.sh $(1)/usr/lib/ttl-guard/watchdog.sh
	$(INSTALL_BIN) ./files/usr/lib/ttl-guard/diag_export.sh $(1)/usr/lib/ttl-guard/diag_export.sh
endef

$(eval $(call BuildPackage,ttl-guard))
