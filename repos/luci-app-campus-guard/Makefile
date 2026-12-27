include $(TOPDIR)/rules.mk

PKG_NAME:=luci-app-campus-guard
PKG_VERSION:=1.0.0
PKG_RELEASE:=1
PKG_LICENSE:=MIT

LUCI_TITLE:=LuCI support for Campus Guard (Ruijie ePortal + TTL + UA2F)
LUCI_DEPENDS:=+luci-base +luci-compat +eportal-authd +ttl-guard +ua2f
LUCI_PKGARCH:=all

include $(TOPDIR)/feeds/luci/luci.mk

# call BuildPackage - OpenWrt buildroot signature
