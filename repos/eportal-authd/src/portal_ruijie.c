#include "portal_ruijie.h"
#include "http_tiny.h"
#include "rsa_ruijie.h"

#include <ctype.h>
#include <stdio.h>
#include <string.h>

static int hex4(const char *p) {
    int v = 0;
    for (int i = 0; i < 4; i++) {
        char c = p[i];
        v <<= 4;
        if (c >= '0' && c <= '9') v |= (c - '0');
        else if (c >= 'a' && c <= 'f') v |= (c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') v |= (c - 'A' + 10);
        else return -1;
    }
    return v;
}

int eportal_extract_json_str(const char *json, const char *key, char *out, size_t out_sz) {
    if (!json || !key || !out || out_sz == 0) return -1;
    out[0] = '\0';

    char pat[128];
    snprintf(pat, sizeof(pat), "\"%s\"", key);
    const char *p = strstr(json, pat);
    if (!p) return -1;
    p += strlen(pat);
    while (*p == ' ' || *p == '\t' || *p == ':') p++;
    if (strncmp(p, "null", 4) == 0) return -1;
    if (*p != '"') return -1;
    p++;

    size_t i = 0;
    while (*p && *p != '"' && i + 1 < out_sz) {
        if (*p == '\\' && p[1]) {
            p++;
            if (*p == 'u' && p[1] && p[2] && p[3] && p[4]) {
                int cp = hex4(p + 1);
                if (cp >= 0) {
                    p += 5;
                    if (cp < 0x80 && i + 1 < out_sz) {
                        out[i++] = (char)cp;
                    } else if (cp < 0x800 && i + 2 < out_sz) {
                        out[i++] = (char)(0xC0 | (cp >> 6));
                        out[i++] = (char)(0x80 | (cp & 0x3F));
                    } else if (i + 3 < out_sz) {
                        out[i++] = (char)(0xE0 | (cp >> 12));
                        out[i++] = (char)(0x80 | ((cp >> 6) & 0x3F));
                        out[i++] = (char)(0x80 | (cp & 0x3F));
                    }
                    continue;
                }
            }
            if (*p == 'n') out[i++] = ' ';
            else if (*p == 'r') { /* skip */ }
            else out[i++] = *p;
            p++;
        } else {
            out[i++] = *p++;
        }
    }
    out[i] = '\0';
    return 0;
}

int eportal_extract_qs_param(const char *qs, const char *key, char *out, size_t out_sz) {
    if (!qs || !key || !out || out_sz == 0) return -1;
    out[0] = '\0';
    size_t klen = strlen(key);
    const char *p = qs;
    while (*p) {
        if (strncmp(p, key, klen) == 0 && p[klen] == '=') {
            const char *v = p + klen + 1;
            const char *amp = strchr(v, '&');
            size_t vlen = amp ? (size_t)(amp - v) : strlen(v);
            if (vlen >= out_sz) vlen = out_sz - 1;
            memcpy(out, v, vlen);
            out[vlen] = '\0';
            return 0;
        }
        const char *next = strchr(p, '&');
        if (!next) break;
        p = next + 1;
    }
    return -1;
}

static int parse_redirect_url(const char *redirect_url, eportal_session_t *sess) {
    if (!redirect_url || !*redirect_url) return -1;
    const char *eportal_pos = strstr(redirect_url, "/eportal/");
    if (!eportal_pos) return -1;

    size_t base_len = (size_t)(eportal_pos - redirect_url);
    if (base_len == 0 || base_len >= sizeof(sess->portal_base)) return -1;
    memcpy(sess->portal_base, redirect_url, base_len);
    sess->portal_base[base_len] = '\0';

    const char *q = strchr(eportal_pos, '?');
    if (q && q[1]) {
        snprintf(sess->query_string, sizeof(sess->query_string), "%s", q + 1);
    } else {
        sess->query_string[0] = '\0';
    }
    return 0;
}

static int extract_js_redirect(const char *html, char *url_out, size_t out_sz) {
    if (!html || !url_out || out_sz == 0) return -1;
    /* Scan directly for any http:// or https:// URL containing /eportal/
       (handles JS location.href, location.replace, and META refresh URL=/url= regardless of case or spacing) */
    const char *p = html;
    while (*p) {
        const char *h1 = strstr(p, "http://");
        const char *h2 = strstr(p, "https://");
        const char *cand = NULL;
        if (h1 && h2) cand = (h1 < h2) ? h1 : h2;
        else cand = h1 ? h1 : h2;
        if (!cand) break;

        size_t j = 0;
        while (cand[j] && cand[j] != '\'' && cand[j] != '"' && cand[j] != '<' && cand[j] != '>' &&
               !isspace((unsigned char)cand[j])) {
            if (j + 1 >= out_sz) break;
            url_out[j] = cand[j];
            j++;
        }
        url_out[j] = '\0';
        if (strstr(url_out, "/eportal/")) return 0;
        p = cand + (j > 0 ? j : 7);
    }
    return -1;
}

static int parse_captive_response(const http_response_t *resp, eportal_session_t *sess) {
    if (resp->cookie[0]) {
        snprintf(sess->cookie, sizeof(sess->cookie), "%s", resp->cookie);
    }
    if ((resp->status_code >= 300 && resp->status_code < 400) && resp->location[0]) {
        if (parse_redirect_url(resp->location, sess) == 0) return 0;
    }
    char js_url[1024];
    if (extract_js_redirect(resp->body, js_url, sizeof(js_url)) == 0) {
        if (parse_redirect_url(js_url, sess) == 0) return 0;
    }
    return -1;
}

eportal_rc_t eportal_probe(const eportal_config_t *cfg, eportal_session_t *sess) {
    http_response_t resp;
    const char *probe_url = cfg->probe_url[0] ? cfg->probe_url : "http://connect.rom.miui.com/generate_204";

    if (http_request("GET", probe_url, cfg->user_agent, NULL, NULL, NULL, cfg->http_timeout_sec, &resp) != 0) {
        /* If DNS is blocked while offline on campus network, try raw-IP captive trigger */
        if (!strstr(probe_url, "127.0.0.1") && !strstr(probe_url, "localhost")) {
            http_response_t ip_resp;
            if (http_request("GET", "http://1.1.1.1/", cfg->user_agent, NULL, NULL, NULL, cfg->http_timeout_sec, &ip_resp) == 0) {
                if (parse_captive_response(&ip_resp, sess) == 0) {
                    return EPORTAL_OFFLINE_CAPTURED;
                }
            }
        }
        snprintf(sess->last_message, sizeof(sess->last_message), "probe connection failed");
        return EPORTAL_NET_ERROR;
    }

    if (resp.status_code == 204) {
        return EPORTAL_ONLINE;
    }

    if (parse_captive_response(&resp, sess) == 0) {
        return EPORTAL_OFFLINE_CAPTURED;
    }

    /* Fallback if user configured explicit portal_url */
    if (cfg->portal_url[0]) {
        snprintf(sess->portal_base, sizeof(sess->portal_base), "%s", cfg->portal_url);
        return EPORTAL_OFFLINE_CAPTURED;
    }

    snprintf(sess->last_message, sizeof(sess->last_message), "unexpected probe status %d", resp.status_code);
    return EPORTAL_NET_ERROR;
}

eportal_rc_t eportal_check_online_info(const eportal_config_t *cfg, eportal_session_t *sess) {
    const char *base = sess->portal_base[0] ? sess->portal_base : cfg->portal_url;
    if (!base || !*base) return EPORTAL_NET_ERROR;

    char url[512];
    snprintf(url, sizeof(url), "%s/eportal/InterFace.do?method=getOnlineUserInfo", base);

    char post_body[384];
    snprintf(post_body, sizeof(post_body), "userIndex=%s", sess->user_index);

    http_response_t resp;
    if (http_request("POST", url, cfg->user_agent, NULL, sess->cookie, post_body, cfg->http_timeout_sec, &resp) != 0) {
        return EPORTAL_NET_ERROR;
    }

    char result[32], ip[64], uidx[256];
    if (eportal_extract_json_str(resp.body, "userIp", ip, sizeof(ip)) == 0 && ip[0]) {
        snprintf(sess->wan_ip, sizeof(sess->wan_ip), "%s", ip);
    }
    if (eportal_extract_json_str(resp.body, "userIndex", uidx, sizeof(uidx)) == 0 && uidx[0]) {
        snprintf(sess->user_index, sizeof(sess->user_index), "%s", uidx);
    }
    if (eportal_extract_json_str(resp.body, "result", result, sizeof(result)) == 0) {
        if (strcmp(result, "success") == 0 || strcmp(result, "wait") == 0) {
            return EPORTAL_ONLINE;
        }
    }
    return EPORTAL_OFFLINE_CAPTURED;
}

static int is_fatal_auth_error(const char *msg) {
    if (!msg || !*msg) return 0;
    const char *patterns[] = {
        "密码错误", "密码不正确", "账号不存在", "用户不存在",
        "欠费", "停机", "禁用", "黑名单",
        "password", "Password", "invalid user", "Wrong", "wrong"
    };
    for (size_t i = 0; i < sizeof(patterns) / sizeof(patterns[0]); i++) {
        if (strstr(msg, patterns[i]) != NULL) return 1;
    }
    return 0;
}

static int encode_field(const char *src, char *dst, size_t dst_sz, int double_enc) {
    if (double_enc) return http_url_encode_double(src, dst, dst_sz);
    return http_url_encode(src, dst, dst_sz);
}

eportal_rc_t eportal_login(const eportal_config_t *cfg, eportal_session_t *sess) {
    const char *base = sess->portal_base[0] ? sess->portal_base : cfg->portal_url;
    if (!base || !*base) {
        snprintf(sess->last_message, sizeof(sess->last_message), "no portal_base available");
        return EPORTAL_NET_ERROR;
    }

    /* Step 1: Query pageInfo for RSA public key & passwordEncrypt flag */
    char qs_enc[2048];
    if (http_url_encode(sess->query_string, qs_enc, sizeof(qs_enc)) != 0) {
        snprintf(sess->last_message, sizeof(sess->last_message), "queryString too long");
        return EPORTAL_AUTH_TEMP_ERR;
    }

    char pageinfo_url[512];
    snprintf(pageinfo_url, sizeof(pageinfo_url), "%s/eportal/InterFace.do?method=pageInfo", base);
    char pi_body[2100];
    snprintf(pi_body, sizeof(pi_body), "queryString=%s", qs_enc);

    char rsa_e[32] = "10001";
    char rsa_n[520] = "";
    char pe_flag[16] = "false";

    http_response_t resp;
    if (http_request("POST", pageinfo_url, cfg->user_agent, NULL, sess->cookie, pi_body, cfg->http_timeout_sec, &resp) == 0) {
        if (resp.cookie[0]) snprintf(sess->cookie, sizeof(sess->cookie), "%s", resp.cookie);
        eportal_extract_json_str(resp.body, "publicKeyExponent", rsa_e, sizeof(rsa_e));
        eportal_extract_json_str(resp.body, "publicKeyModulus", rsa_n, sizeof(rsa_n));
        eportal_extract_json_str(resp.body, "passwordEncrypt", pe_flag, sizeof(pe_flag));
    }

    /* Decide whether to RSA-encrypt */
    int use_encrypt = 0;
    if (strcmp(cfg->encrypt_mode, "always") == 0) {
        use_encrypt = 1;
    } else if (strcmp(cfg->encrypt_mode, "never") == 0) {
        use_encrypt = 0;
    } else {
        /* auto: encrypt whenever portal provided a valid modulus and (passwordEncrypt==true or modulus present) */
        use_encrypt = (rsa_n[0] != '\0' && (strcmp(pe_flag, "true") == 0 || strlen(rsa_n) >= 256));
    }

    char final_pwd[600];
    const char *encrypt_str = "false";
    if (use_encrypt && rsa_n[0] != '\0') {
        char mac[64] = "111111111";
        if (eportal_extract_qs_param(sess->query_string, "mac", mac, sizeof(mac)) != 0 || mac[0] == '\0') {
            strcpy(mac, "111111111");
        }
        char secret[256];
        snprintf(secret, sizeof(secret), "%s>%s", cfg->password, mac);
        if (ruijie_rsa_encrypt_hex(secret, rsa_e, rsa_n, final_pwd, sizeof(final_pwd)) != 0) {
            snprintf(sess->last_message, sizeof(sess->last_message), "RSA encryption failed");
            return EPORTAL_AUTH_TEMP_ERR;
        }
        encrypt_str = "true";
    } else {
        snprintf(final_pwd, sizeof(final_pwd), "%s", cfg->password);
        encrypt_str = "false";
    }

    /* Step 2: Build login POST body matching Ruijie login_bch.js */
    char enc_user[384], enc_pwd[1800], enc_svc[384], enc_pe[32];
    if (encode_field(cfg->username, enc_user, sizeof(enc_user), cfg->double_encode) != 0 ||
        encode_field(final_pwd, enc_pwd, sizeof(enc_pwd), cfg->double_encode) != 0 ||
        encode_field(cfg->service, enc_svc, sizeof(enc_svc), cfg->double_encode) != 0 ||
        encode_field(encrypt_str, enc_pe, sizeof(enc_pe), cfg->double_encode) != 0) {
        snprintf(sess->last_message, sizeof(sess->last_message), "form encode overflow");
        return EPORTAL_AUTH_TEMP_ERR;
    }

    char login_body[5120];
    snprintf(
        login_body, sizeof(login_body),
        "userId=%s&password=%s&service=%s&queryString=%s&operatorPwd=&operatorUserId=&validcode=&passwordEncrypt=%s",
        enc_user, enc_pwd, enc_svc, qs_enc, enc_pe
    );

    char login_url[512], referer[1408];
    snprintf(login_url, sizeof(login_url), "%s/eportal/InterFace.do?method=login", base);
    snprintf(referer, sizeof(referer), "%s/eportal/index.jsp?%s", base, sess->query_string);

    if (http_request("POST", login_url, cfg->user_agent, referer, sess->cookie, login_body, cfg->http_timeout_sec, &resp) != 0) {
        snprintf(sess->last_message, sizeof(sess->last_message), "login HTTP request failed");
        return EPORTAL_NET_ERROR;
    }

    char result[32], msg[256], uidx[256];
    eportal_extract_json_str(resp.body, "result", result, sizeof(result));
    eportal_extract_json_str(resp.body, "message", msg, sizeof(msg));
    if (eportal_extract_json_str(resp.body, "userIndex", uidx, sizeof(uidx)) == 0 && uidx[0]) {
        snprintf(sess->user_index, sizeof(sess->user_index), "%s", uidx);
    }

    if (strcmp(result, "success") == 0) {
        snprintf(sess->last_message, sizeof(sess->last_message), "%s", msg[0] ? msg : "login success");
        return EPORTAL_AUTH_SUCCESS;
    }

    snprintf(sess->last_message, sizeof(sess->last_message), "%s", msg[0] ? msg : "login failed");
    if (is_fatal_auth_error(msg)) {
        return EPORTAL_AUTH_FATAL;
    }
    return EPORTAL_AUTH_TEMP_ERR;
}

int eportal_logout(const eportal_config_t *cfg, eportal_session_t *sess) {
    const char *base = sess->portal_base[0] ? sess->portal_base : cfg->portal_url;
    if (!base || !*base) return -1;

    char url[512], body[384];
    snprintf(url, sizeof(url), "%s/eportal/InterFace.do?method=logout", base);
    snprintf(body, sizeof(body), "userIndex=%s", sess->user_index);

    http_response_t resp;
    if (http_request("POST", url, cfg->user_agent, NULL, sess->cookie, body, cfg->http_timeout_sec, &resp) != 0) {
        return -2;
    }
    sess->user_index[0] = '\0';
    return (resp.status_code == 200) ? 0 : -3;
}
