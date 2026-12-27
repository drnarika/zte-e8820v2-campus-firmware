#!/bin/sh
# 64MB low-memory watchdog & scheduled idle-reboot cron sync (zero resident daemon).
# Usage: watchdog.sh check | sync-cron

ACTION="${1:-check}"
CRON_FILE="/etc/crontabs/root"

load_cfg() {
	if [ -f /lib/functions.sh ]; then
		. /lib/functions.sh
		config_load ttl_guard
		config_get_bool WD_ENABLED watchdog enabled 1
		config_get MIN_FREE_MB watchdog min_free_mb "8"
		config_get CRIT_FREE_MB watchdog critical_free_mb "5"
		config_get_bool REBOOT_ENABLED watchdog auto_reboot_enabled 0
		config_get REBOOT_DOW watchdog auto_reboot_weekday "3"
		config_get REBOOT_HOUR watchdog auto_reboot_hour "4"
	else
		WD_ENABLED="${WD_ENABLED:-1}"
		MIN_FREE_MB="${MIN_FREE_MB:-8}"
		CRIT_FREE_MB="${CRIT_FREE_MB:-5}"
		REBOOT_ENABLED="${REBOOT_ENABLED:-0}"
		REBOOT_DOW="${REBOOT_DOW:-3}"
		REBOOT_HOUR="${REBOOT_HOUR:-4}"
	fi
}

get_avail_mb() {
	awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 64
}

run_check() {
	[ "$WD_ENABLED" = "1" ] || return 0
	avail="$(get_avail_mb)"
	case "$avail" in ''|*[!0-9]*) return 0 ;; esac
	case "$MIN_FREE_MB" in ''|*[!0-9]*) MIN_FREE_MB=8 ;; esac
	case "$CRIT_FREE_MB" in ''|*[!0-9]*) CRIT_FREE_MB=5 ;; esac

	if [ "$avail" -lt "$MIN_FREE_MB" ]; then
		logger -t campus-watchdog "MemAvailable=${avail}MB < ${MIN_FREE_MB}MB, dropping page caches"
		sync
		echo 3 > /proc/sys/vm/drop_caches 2>/dev/null || true
		avail="$(get_avail_mb)"
	fi

	if [ "$avail" -lt "$CRIT_FREE_MB" ]; then
		logger -t campus-watchdog "CRITICAL MemAvailable=${avail}MB < ${CRIT_FREE_MB}MB, recycling non-essential daemons"
		/etc/init.d/nlbwmon restart >/dev/null 2>&1 || true
		/etc/init.d/uhttpd restart >/dev/null 2>&1 || true
	fi
}

sync_cron() {
	mkdir -p /etc/crontabs
	touch "$CRON_FILE"
	tmp="${CRON_FILE}.tmp.$$"
	grep -v -E 'campus-guard-watchdog|campus-guard-reboot' "$CRON_FILE" > "$tmp" 2>/dev/null || true

	if [ "$WD_ENABLED" = "1" ]; then
		echo "*/10 * * * * /usr/lib/ttl-guard/watchdog.sh check # campus-guard-watchdog" >> "$tmp"
	fi

	if [ "$REBOOT_ENABLED" = "1" ]; then
		case "$REBOOT_DOW" in [0-6]) ;; *) REBOOT_DOW=3 ;; esac
		case "$REBOOT_HOUR" in ''|*[!0-9]*) REBOOT_HOUR=4 ;; esac
		[ "$REBOOT_HOUR" -ge 0 ] && [ "$REBOOT_HOUR" -le 23 ] || REBOOT_HOUR=4
		echo "0 ${REBOOT_HOUR} * * ${REBOOT_DOW} sleep 70 && touch /etc/banner && reboot # campus-guard-reboot" >> "$tmp"
	fi

	mv "$tmp" "$CRON_FILE"
	if [ -x /etc/init.d/cron ]; then
		/etc/init.d/cron enable >/dev/null 2>&1 || true
		/etc/init.d/cron restart >/dev/null 2>&1 || true
	fi
}

load_cfg
case "$ACTION" in
	sync-cron)
		sync_cron
		;;
	check|*)
		run_check
		;;
esac
