#include "http_tiny.h"
#include "portal_ruijie.h"
#include "rsa_ruijie.h"

#include <ctype.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef _WIN32
  #define WIN32_LEAN_AND_MEAN
  #include <windows.h>
  static void sleep_sec(int s) { Sleep((DWORD)s * 1000); }
#else
  #include <unistd.h>
  static void sleep_sec(int s) { sleep((unsigned int)s); }
#endif

static volatile sig_atomic_t g_stop = 0;
static volatile sig_atomic_t g_force_relogin = 0;

static void handle_sig(int sig) {
    if (sig == SIGINT || sig == SIGTERM) {
        g_stop = 1;
    }
#ifndef _WIN32
    else if (sig == SIGUSR1) {
        g_force_relogin = 1;
    }
#endif
}

static void trim_line(char *s) {
    size_t len = strlen(s);
    while (len > 0 && (s[len - 1] == '\r' || s[len - 1] == '\n' || s[len - 1] == ' ' || s[len - 1] == '\t')) {
        s[--len] = '\0';
    }
}

static void init_default_config(eportal_config_t *cfg) {
    memset(cfg, 0, sizeof(*cfg));
    cfg->enabled = 1;
    snprintf(cfg->probe_url, sizeof(cfg->probe_url), "http://connect.rom.miui.com/generate_204");
    snprintf(cfg->user_agent, sizeof(cfg->user_agent),
             "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36");
    snprintf(cfg->encrypt_mode, sizeof(cfg->encrypt_mode), "auto");
    cfg->double_encode = 1;
    cfg->check_interval_sec = 45;
    cfg->min_backoff_sec = 4;
    cfg->max_backoff_sec = 300;
    cfg->http_timeout_sec = 6;
    snprintf(cfg->status_file, sizeof(cfg->status_file), "/var/run/eportal-authd.status");
}

static int load_config(const char *path, eportal_config_t *cfg) {
    init_default_config(cfg);
    FILE *f = fopen(path, "r");
    if (!f) return -1;

    char line[1024];
    while (fgets(line, sizeof(line), f)) {
        trim_line(line);
        if (line[0] == '\0' || line[0] == '#') continue;
        char *eq = strchr(line, '=');
        if (!eq) continue;
        *eq = '\0';
        char *k = line;
        char *v = eq + 1;
        while (*k == ' ' || *k == '\t') k++;
        while (*v == ' ' || *v == '\t') v++;

        if (strcmp(k, "enabled") == 0) cfg->enabled = atoi(v);
        else if (strcmp(k, "username") == 0) snprintf(cfg->username, sizeof(cfg->username), "%s", v);
        else if (strcmp(k, "password") == 0) snprintf(cfg->password, sizeof(cfg->password), "%s", v);
        else if (strcmp(k, "service") == 0) snprintf(cfg->service, sizeof(cfg->service), "%s", v);
        else if (strcmp(k, "portal_url") == 0) snprintf(cfg->portal_url, sizeof(cfg->portal_url), "%s", v);
        else if (strcmp(k, "probe_url") == 0) snprintf(cfg->probe_url, sizeof(cfg->probe_url), "%s", v);
        else if (strcmp(k, "user_agent") == 0) snprintf(cfg->user_agent, sizeof(cfg->user_agent), "%s", v);
        else if (strcmp(k, "encrypt_mode") == 0) snprintf(cfg->encrypt_mode, sizeof(cfg->encrypt_mode), "%s", v);
        else if (strcmp(k, "double_encode") == 0) cfg->double_encode = atoi(v);
        else if (strcmp(k, "check_interval") == 0) cfg->check_interval_sec = atoi(v);
        else if (strcmp(k, "min_backoff") == 0) cfg->min_backoff_sec = atoi(v);
        else if (strcmp(k, "max_backoff") == 0) cfg->max_backoff_sec = atoi(v);
        else if (strcmp(k, "http_timeout") == 0) cfg->http_timeout_sec = atoi(v);
        else if (strcmp(k, "status_file") == 0) snprintf(cfg->status_file, sizeof(cfg->status_file), "%s", v);
    }
    fclose(f);

    if (cfg->check_interval_sec < 1) cfg->check_interval_sec = 45;
    if (cfg->min_backoff_sec < 1) cfg->min_backoff_sec = 4;
    if (cfg->max_backoff_sec < cfg->min_backoff_sec) cfg->max_backoff_sec = 300;
    return 0;
}

static void json_escape(const char *src, char *dst, size_t dst_sz) {
    size_t di = 0;
    for (size_t i = 0; src && src[i] && di + 2 < dst_sz; i++) {
        unsigned char c = (unsigned char)src[i];
        if (c == '"' || c == '\\') {
            dst[di++] = '\\';
            dst[di++] = (char)c;
        } else if (c >= 0x20) {
            dst[di++] = (char)c;
        }
    }
    dst[di] = '\0';
}

static void write_status(
    const eportal_config_t *cfg,
    const eportal_session_t *sess,
    const char *state,
    int retry_count,
    long last_login_ts
) {
    if (!cfg->status_file[0]) return;
    char tmp_path[300];
    snprintf(tmp_path, sizeof(tmp_path), "%s.tmp", cfg->status_file);

    FILE *f = fopen(tmp_path, "w");
    if (!f) return;

    char msg_esc[512], portal_esc[300], ip_esc[80];
    json_escape(sess->last_message, msg_esc, sizeof(msg_esc));
    json_escape(sess->portal_base[0] ? sess->portal_base : cfg->portal_url, portal_esc, sizeof(portal_esc));
    json_escape(sess->wan_ip, ip_esc, sizeof(ip_esc));

    long now = (long)time(NULL);
    fprintf(
        f,
        "{\"state\":\"%s\",\"last_check\":%ld,\"last_login\":%ld,\"retry_count\":%d,"
        "\"portal_url\":\"%s\",\"wan_ip\":\"%s\",\"message\":\"%s\"}\n",
        state, now, last_login_ts, retry_count, portal_esc, ip_esc, msg_esc
    );
    fclose(f);
    remove(cfg->status_file);
    rename(tmp_path, cfg->status_file);
}

int main(int argc, char **argv) {
    if (argc == 5 && strcmp(argv[1], "--rsa-test") == 0) {
        char hex[600];
        int rc = ruijie_rsa_encrypt_hex(argv[2], argv[3], argv[4], hex, sizeof(hex));
        if (rc != 0) {
            fprintf(stderr, "rsa_error=%d\n", rc);
            return 1;
        }
        printf("%s\n", hex);
        return 0;
    }

    const char *config_path = "/var/etc/eportal-authd.conf";
    int once_mode = 0;
    int logout_mode = 0;
    int max_cycles = 0; /* 0 = infinite */

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "--config") == 0 && i + 1 < argc) {
            config_path = argv[++i];
        } else if (strcmp(argv[i], "--once") == 0) {
            once_mode = 1;
        } else if (strcmp(argv[i], "--logout") == 0) {
            logout_mode = 1;
        } else if (strcmp(argv[i], "--max-cycles") == 0 && i + 1 < argc) {
            max_cycles = atoi(argv[++i]);
        }
    }

    eportal_config_t cfg;
    if (load_config(config_path, &cfg) != 0) {
        fprintf(stderr, "[eportal-authd] failed to load config: %s\n", config_path);
        return 1;
    }

    if (http_net_init() != 0) {
        fprintf(stderr, "[eportal-authd] network init failed\n");
        return 1;
    }

    signal(SIGINT, handle_sig);
    signal(SIGTERM, handle_sig);
#ifndef _WIN32
    signal(SIGUSR1, handle_sig);
#endif

    eportal_session_t sess;
    memset(&sess, 0, sizeof(sess));
    if (cfg.portal_url[0]) {
        snprintf(sess.portal_base, sizeof(sess.portal_base), "%s", cfg.portal_url);
    }

    if (logout_mode) {
        int rc = eportal_logout(&cfg, &sess);
        snprintf(sess.last_message, sizeof(sess.last_message), rc == 0 ? "logged out" : "logout failed");
        write_status(&cfg, &sess, "OFFLINE", 0, 0);
        http_net_cleanup();
        return rc == 0 ? 0 : 1;
    }

    int backoff = cfg.min_backoff_sec;
    int retry_count = 0;
    long last_login_ts = 0;
    int cycles = 0;

    while (!g_stop) {
        cycles++;
        eportal_rc_t st;

        if (g_force_relogin) {
            g_force_relogin = 0;
            st = eportal_probe(&cfg, &sess);
            if (st == EPORTAL_ONLINE) {
                st = EPORTAL_OFFLINE_CAPTURED;
            }
        } else {
            st = eportal_probe(&cfg, &sess);
        }

        if (st == EPORTAL_ONLINE) {
            /* Refresh online session info (IP / userIndex) opportunistically */
            eportal_check_online_info(&cfg, &sess);
            snprintf(sess.last_message, sizeof(sess.last_message), "online");
            retry_count = 0;
            backoff = cfg.min_backoff_sec;
            write_status(&cfg, &sess, "ONLINE", retry_count, last_login_ts);
            if (once_mode) {
                http_net_cleanup();
                return 0;
            }
            if (max_cycles > 0 && cycles >= max_cycles) break;
            sleep_sec(cfg.check_interval_sec);
            continue;
        }

        if (st == EPORTAL_OFFLINE_CAPTURED) {
            write_status(&cfg, &sess, "CONNECTING", retry_count, last_login_ts);
            eportal_rc_t lrc = eportal_login(&cfg, &sess);
            if (lrc == EPORTAL_AUTH_SUCCESS) {
                last_login_ts = (long)time(NULL);
                retry_count = 0;
                backoff = cfg.min_backoff_sec;
                eportal_check_online_info(&cfg, &sess);
                write_status(&cfg, &sess, "ONLINE", retry_count, last_login_ts);
                fprintf(stdout, "[eportal-authd] login success (%s)\n", sess.last_message);
                fflush(stdout);
                if (once_mode) {
                    http_net_cleanup();
                    return 0;
                }
                if (max_cycles > 0 && cycles >= max_cycles) break;
                sleep_sec(cfg.check_interval_sec);
                continue;
            } else if (lrc == EPORTAL_AUTH_FATAL) {
                write_status(&cfg, &sess, "AUTH_ERROR", retry_count, last_login_ts);
                fprintf(stderr, "[eportal-authd] FATAL auth error, halting retries: %s\n", sess.last_message);
                fflush(stderr);
                http_net_cleanup();
                return 2;
            }
        }

        /* Network error or temporary login failure: exponential backoff */
        retry_count++;
        write_status(&cfg, &sess, "OFFLINE", retry_count, last_login_ts);
        fprintf(stderr, "[eportal-authd] retry #%d in %ds (%s)\n", retry_count, backoff, sess.last_message);
        fflush(stderr);
        if (once_mode) {
            http_net_cleanup();
            return 1;
        }
        if (max_cycles > 0 && cycles >= max_cycles) break;
        sleep_sec(backoff);
        backoff *= 2;
        if (backoff > cfg.max_backoff_sec) backoff = cfg.max_backoff_sec;
    }

    http_net_cleanup();
    return 0;
}
