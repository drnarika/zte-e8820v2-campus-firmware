include $(TOPDIR)/rules.mk

PKG_NAME:=ua2f
PKG_VERSION:=5.2.0
PKG_RELEASE:=1

PKG_SOURCE_PROTO:=git
PKG_SOURCE_URL:=https://github.com/Zxilly/UA2F.git
PKG_SOURCE_VERSION:=v5.2.0
PKG_MIRROR_HASH:=skip

PKG_LICENSE:=GPL-3.0-only
PKG_LICENSE_FILE:=LICENSE

CMAKE_BINARY_SUBDIR:=build

include $(INCLUDE_DIR)/package.mk
include $(INCLUDE_DIR)/cmake.mk

define Package/ua2f
  SECTION:=net
  CATEGORY:=Network
  SUBMENU:=Routing and Redirection
  TITLE:=Change User-Agent to Fwords on the fly (64MB-tuned)
  URL:=https://github.com/Zxilly/UA2F
  DEPENDS:= \
    +libnetfilter-conntrack \
    +libnetfilter-queue \
    +(mips||mipsel):libatomic \
    +libpthread \
    +libuci \
    +ip-full \
    +iptables-mod-conntrack-extra \
    +iptables-mod-filter \
    +iptables-mod-nfqueue \
    +iptables-mod-tproxy
endef

define Package/ua2f/config
  config UA2F_CUSTOM_USER_AGENT
    bool "Enable custom User-Agent"
    depends on PACKAGE_ua2f
    default n

  config UA2F_USER_AGENT_STRING
    string "Custom User-Agent string"
    depends on UA2F_CUSTOM_USER_AGENT
    default "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

  config UA2F_ENABLE_LIBBACKTRACE
    bool "Enable libbacktrace support"
    depends on PACKAGE_ua2f
    default n
endef

# Avoid UA2F CMakeLists auto-enabling gcov coverage when ENV{CI} is set in GitHub Actions
define Build/Prepare
	$(call Build/Prepare/Default)
	$(SED) 's/if(DEFINED ENV{CI})/if(FALSE)/g' $(PKG_BUILD_DIR)/CMakeLists.txt
endef

CMAKE_OPTIONS += \
	-DUA2F_VERSION_STR="$(PKG_VERSION)" \
	-DUA2F_CUSTOM_USER_AGENT=$(if $(CONFIG_UA2F_CUSTOM_USER_AGENT),ON,OFF) \
	-DUA2F_USER_AGENT_STRING="$(CONFIG_UA2F_USER_AGENT_STRING)" \
	-DUA2F_ENABLE_BACKTRACE=$(if $(CONFIG_UA2F_ENABLE_LIBBACKTRACE),ON,OFF) \
	-DUA2F_ENABLE_COVERAGE=OFF \
	-DUA2F_MAX_HTTP_SESSIONS=256 \
	-DCMAKE_BUILD_TYPE=MinSizeRel

define Package/ua2f/description
  Lightweight C daemon that rewrites cleartext HTTP User-Agent headers via NFQUEUE
  to resist campus network multi-device NAT detection, tuned for 64MB RAM routers.
endef

define Package/ua2f/install
	$(INSTALL_DIR) $(1)/usr/bin $(1)/etc/config $(1)/etc/init.d
	$(INSTALL_BIN) $(PKG_INSTALL_DIR)/usr/bin/ua2f $(1)/usr/bin/ua2f
	$(INSTALL_CONF) ./files/ua2f.config $(1)/etc/config/ua2f
	$(INSTALL_BIN) $(PKG_BUILD_DIR)/openwrt/files/ua2f.init $(1)/etc/init.d/ua2f
endef

define Package/ua2f/postinst
#!/bin/sh
[ -n "$${IPKG_INSTROOT}" ] || {
	uci -q delete firewall.ua2f
	uci -q batch <<-EOF >/dev/null
		set firewall.ua2f=include
		set firewall.ua2f.type=script
		set firewall.ua2f.path=/var/etc/ua2f.include
		set firewall.ua2f.reload=1
	EOF
	uci -q commit firewall
	exit 0
}
endef

$(eval $(call BuildPackage,ua2f))
