#ifndef PORTAL_RUIJIE_H
#define PORTAL_RUIJIE_H

#include <stddef.h>

typedef struct {
    int enabled;
    char username[128];
    char password[128];
    char service[128];
    char portal_url[256];      /* Optional override, e.g. http://10.0.0.1 */
    char probe_url[256];       /* Default http://connect.rom.miui.com/generate_204 */
    char user_agent[256];
    char encrypt_mode[16];     /* auto | always | never */
    int double_encode;         /* 1 = Ruijie login_bch.js double encodeURIComponent, 0 = single */
    int check_interval_sec;    /* Default 45 */
    int min_backoff_sec;       /* Default 4 */
    int max_backoff_sec;       /* Default 300 */
    int http_timeout_sec;      /* Default 6 */
    char status_file[256];     /* Default /var/run/eportal-authd.status */
} eportal_config_t;

typedef struct {
    char portal_base[256];     /* e.g. http://10.0.0.1 */
    char query_string[1024];
    char user_index[256];
    char wan_ip[64];
    char cookie[512];
    char last_message[256];
} eportal_session_t;

typedef enum {
    EPORTAL_ONLINE = 0,
    EPORTAL_OFFLINE_CAPTURED = 1,
    EPORTAL_NET_ERROR = 2,
    EPORTAL_AUTH_SUCCESS = 3,
    EPORTAL_AUTH_FATAL = 4,    /* Wrong password / invalid account -> stop retrying */
    EPORTAL_AUTH_TEMP_ERR = 5
} eportal_rc_t;

int eportal_extract_json_str(const char *json, const char *key, char *out, size_t out_sz);
int eportal_extract_qs_param(const char *qs, const char *key, char *out, size_t out_sz);

eportal_rc_t eportal_probe(const eportal_config_t *cfg, eportal_session_t *sess);
eportal_rc_t eportal_check_online_info(const eportal_config_t *cfg, eportal_session_t *sess);
eportal_rc_t eportal_login(const eportal_config_t *cfg, eportal_session_t *sess);
int eportal_logout(const eportal_config_t *cfg, eportal_session_t *sess);

#endif /* PORTAL_RUIJIE_H */
