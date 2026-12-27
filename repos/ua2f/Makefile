include $(TOPDIR)/rules.mk

PKG_NAME:=UA2F
PKG_VERSION:=4.0.6
PKG_RELEASE:=1

PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL:=https://github.com/Zxilly/UA2F.git
PKG_SOURCE_VERSION:=v4.0.6
PKG_MIRROR_HASH:=skip

PKG_LICENSE:=GPL-3.0-only
PKG_LICENSE_FILE:=LICENSE

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

define Package/ua2f
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Routing and Redirection
  TITLE:=Change User-Agent to Fwords on the fly (16KB 64MB-tuned)
  URL:=https://github.com/Zxilly/UA2F
  DEPENDS:= \
    +iptables-mod-conntrack-extra \
    +iptables-mod-filter \
    +iptables-mod-nfqueue \
    +libnetfilter-conntrack \
    +libnetfilter-queue
endef

define Package/ua2f/description
  Ultra-lightweight C daemon (~16 KB on MIPS32) that rewrites cleartext HTTP
  User-Agent headers via NFQUEUE to resist campus network multi-device NAT detection.
endef

define Package/ua2f/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/etc/config $(1)/etc/init.d $(1)/etc/uci-defaults
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/ua2f $(1)/usr/bin/ua2f
	$(INSTALL_CONF) ./files/ua2f.config $(1)/etc/config/ua2f
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/openwrt/files/ua2f.init $(1)/etc/init.d/ua2f
	sed -i 's/IPT_M="iptables -t mangle"/IPT_M="iptables -w 5 -t mangle"/; s/IPT6_M="ip6tables -t mangle"/IPT6_M="ip6tables -w 5 -t mangle"/' $(1)/etc/init.d/ua2f
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/openwrt/files/ua2f.uci $(1)/etc/uci-defaults/80-ua2f
endef

$(eval $(call BuildPackage,ua2f))
