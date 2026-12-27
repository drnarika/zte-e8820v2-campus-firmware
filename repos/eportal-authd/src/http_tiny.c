#include "http_tiny.h"

#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
  #define WIN32_LEAN_AND_MEAN
  #include <winsock2.h>
  #include <ws2tcpip.h>
  typedef SOCKET sock_t;
  #define INVALID_SOCK INVALID_SOCKET
  #define CLOSE_SOCK(s) closesocket(s)
  #define STRNCASECMP _strnicmp
#else
  #include <arpa/inet.h>
  #include <netdb.h>
  #include <sys/socket.h>
  #include <sys/time.h>
  #include <unistd.h>
  typedef int sock_t;
  #define INVALID_SOCK (-1)
  #define CLOSE_SOCK(s) close(s)
  #define STRNCASECMP strncasecmp
#endif

int http_net_init(void) {
#ifdef _WIN32
    WSADATA wsa;
    return WSAStartup(MAKEWORD(2, 2), &wsa) == 0 ? 0 : -1;
#else
    return 0;
#endif
}

void http_net_cleanup(void) {
#ifdef _WIN32
    WSACleanup();
#endif
}

int http_url_encode(const char *src, char *dst, size_t dst_size) {
    static const char hex[] = "0123456789ABCDEF";
    size_t di = 0;
    for (size_t i = 0; src && src[i]; i++) {
        unsigned char c = (unsigned char)src[i];
        if (isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
            if (di + 1 >= dst_size) return -1;
            dst[di++] = (char)c;
        } else {
            if (di + 3 >= dst_size) return -1;
            dst[di++] = '%';
            dst[di++] = hex[c >> 4];
            dst[di++] = hex[c & 0x0F];
        }
    }
    if (di >= dst_size) return -1;
    dst[di] = '\0';
    return 0;
}

int http_url_encode_double(const char *src, char *dst, size_t dst_size) {
    char mid[4096];
    if (http_url_encode(src, mid, sizeof(mid)) != 0) return -1;
    return http_url_encode(mid, dst, dst_size);
}

int http_parse_url(const char *url, char *host, size_t host_sz, int *port, char *path, size_t path_sz) {
    if (!url) return -1;
    const char *p = url;
    if (STRNCASECMP(p, "http://", 7) == 0) {
        p += 7;
    } else if (STRNCASECMP(p, "https://", 8) == 0) {
        return -2; /* Campus portals use HTTP; HTTPS not supported by tiny client */
    }
    const char *slash = strchr(p, '/');
    const char *host_end = slash ? slash : (p + strlen(p));
    const char *colon = memchr(p, ':', (size_t)(host_end - p));

    *port = 80;
    size_t hlen;
    if (colon) {
        hlen = (size_t)(colon - p);
        *port = atoi(colon + 1);
        if (*port <= 0 || *port > 65535) *port = 80;
    } else {
        hlen = (size_t)(host_end - p);
    }
    if (hlen == 0 || hlen + 1 > host_sz) return -1;
    memcpy(host, p, hlen);
    host[hlen] = '\0';

    if (slash) {
        if (strlen(slash) + 1 > path_sz) return -1;
        strcpy(path, slash);
    } else {
        if (path_sz < 2) return -1;
        strcpy(path, "/");
    }
    return 0;
}

static size_t decode_chunked(const char *in, size_t in_len, char *out, size_t out_cap) {
    size_t pos = 0, out_pos = 0;
    while (pos < in_len) {
        const char *crlf = strstr(in + pos, "\r\n");
        if (!crlf) break;
        size_t chunk_len = (size_t)strtoul(in + pos, NULL, 16);
        pos = (size_t)(crlf - in) + 2;
        if (chunk_len == 0) break;
        if (pos + chunk_len > in_len) chunk_len = in_len - pos;
        size_t to_copy = chunk_len;
        if (out_pos + to_copy >= out_cap) to_copy = (out_cap - 1) - out_pos;
        if (to_copy > 0) {
            memcpy(out + out_pos, in + pos, to_copy);
            out_pos += to_copy;
        }
        pos += chunk_len;
        if (pos + 2 <= in_len && in[pos] == '\r' && in[pos + 1] == '\n') pos += 2;
    }
    out[out_pos] = '\0';
    return out_pos;
}

int http_request(
    const char *method,
    const char *url,
    const char *user_agent,
    const char *referer,
    const char *cookie,
    const char *body,
    int timeout_sec,
    http_response_t *resp
) {
    if (!method || !url || !resp) return -1;
    memset(resp, 0, sizeof(*resp));

    char host[256], path[2048];
    int port = 80;
    if (http_parse_url(url, host, sizeof(host), &port, path, sizeof(path)) != 0) {
        return -2;
    }

    char port_str[16];
    snprintf(port_str, sizeof(port_str), "%d", port);

    struct addrinfo hints, *res = NULL;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    if (getaddrinfo(host, port_str, &hints, &res) != 0 || !res) {
        return -3;
    }

    sock_t s = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
    if (s == INVALID_SOCK) {
        freeaddrinfo(res);
        return -4;
    }

    if (timeout_sec <= 0) timeout_sec = 5;
#ifdef _WIN32
    DWORD tv = (DWORD)(timeout_sec * 1000);
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char *)&tv, sizeof(tv));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, (const char *)&tv, sizeof(tv));
#else
    struct timeval tv;
    tv.tv_sec = timeout_sec;
    tv.tv_usec = 0;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
#endif

    if (connect(s, res->ai_addr, (int)res->ai_addrlen) != 0) {
        CLOSE_SOCK(s);
        freeaddrinfo(res);
        return -5;
    }
    freeaddrinfo(res);

    char req[8192];
    size_t body_len = body ? strlen(body) : 0;
    const char *ua = (user_agent && *user_agent) ? user_agent : "Mozilla/5.0";
    char host_hdr[280];
    if (port == 80) snprintf(host_hdr, sizeof(host_hdr), "%s", host);
    else snprintf(host_hdr, sizeof(host_hdr), "%s:%d", host, port);

    int n = snprintf(
        req, sizeof(req),
        "%s %s HTTP/1.1\r\n"
        "Host: %s\r\n"
        "User-Agent: %s\r\n"
        "Accept: */*\r\n"
        "Accept-Language: zh-CN,zh;q=0.9\r\n"
        "Connection: close\r\n",
        method, path, host_hdr, ua
    );
    if (referer && *referer && n > 0 && (size_t)n < sizeof(req)) {
        n += snprintf(req + n, sizeof(req) - (size_t)n, "Referer: %s\r\n", referer);
    }
    if (cookie && *cookie && n > 0 && (size_t)n < sizeof(req)) {
        n += snprintf(req + n, sizeof(req) - (size_t)n, "Cookie: %s\r\n", cookie);
    }
    if (strcmp(method, "POST") == 0 && n > 0 && (size_t)n < sizeof(req)) {
        n += snprintf(
            req + n, sizeof(req) - (size_t)n,
            "Content-Type: application/x-www-form-urlencoded; charset=UTF-8\r\n"
            "Content-Length: %lu\r\n",
            (unsigned long)body_len
        );
    }
    if (n <= 0 || (size_t)n + 3 + body_len >= sizeof(req)) {
        CLOSE_SOCK(s);
        return -6;
    }
    memcpy(req + n, "\r\n", 2);
    n += 2;
    if (body_len > 0) {
        memcpy(req + n, body, body_len);
        n += (int)body_len;
    }

    int sent_total = 0;
    while (sent_total < n) {
        int r = (int)send(s, req + sent_total, n - sent_total, 0);
        if (r <= 0) {
            CLOSE_SOCK(s);
            return -7;
        }
        sent_total += r;
    }

    char raw[24576];
    size_t raw_len = 0;
    while (raw_len + 1 < sizeof(raw)) {
        int r = (int)recv(s, raw + raw_len, (int)(sizeof(raw) - 1 - raw_len), 0);
        if (r <= 0) break;
        raw_len += (size_t)r;
    }
    raw[raw_len] = '\0';
    CLOSE_SOCK(s);

    if (raw_len == 0) return -8;

    const char *hdr_end = strstr(raw, "\r\n\r\n");
    if (!hdr_end) return -9;

    /* Status line */
    const char *sp = strchr(raw, ' ');
    if (!sp || sp > hdr_end) return -10;
    resp->status_code = atoi(sp + 1);

    /* Parse headers */
    int is_chunked = 0;
    const char *line = strstr(raw, "\r\n");
    while (line && line < hdr_end) {
        line += 2;
        if (line >= hdr_end) break;
        const char *eol = strstr(line, "\r\n");
        if (!eol || eol > hdr_end) break;
        size_t llen = (size_t)(eol - line);

        if (llen > 9 && STRNCASECMP(line, "Location:", 9) == 0) {
            const char *v = line + 9;
            while (v < eol && (*v == ' ' || *v == '\t')) v++;
            size_t vlen = (size_t)(eol - v);
            if (vlen >= sizeof(resp->location)) vlen = sizeof(resp->location) - 1;
            memcpy(resp->location, v, vlen);
            resp->location[vlen] = '\0';
        } else if (llen > 11 && STRNCASECMP(line, "Set-Cookie:", 11) == 0) {
            const char *v = line + 11;
            while (v < eol && (*v == ' ' || *v == '\t')) v++;
            const char *semi = memchr(v, ';', (size_t)(eol - v));
            size_t vlen = semi ? (size_t)(semi - v) : (size_t)(eol - v);
            if (resp->cookie[0] == '\0' && vlen < sizeof(resp->cookie)) {
                memcpy(resp->cookie, v, vlen);
                resp->cookie[vlen] = '\0';
            }
        } else if (llen > 18 && STRNCASECMP(line, "Transfer-Encoding:", 18) == 0) {
            if (strstr(line, "chunked") && strstr(line, "chunked") < eol) {
                is_chunked = 1;
            }
        }
        line = eol;
    }

    const char *body_start = hdr_end + 4;
    size_t blen = raw_len - (size_t)(body_start - raw);
    if (is_chunked) {
        resp->body_len = decode_chunked(body_start, blen, resp->body, sizeof(resp->body));
    } else {
        if (blen >= sizeof(resp->body)) blen = sizeof(resp->body) - 1;
        memcpy(resp->body, body_start, blen);
        resp->body[blen] = '\0';
        resp->body_len = blen;
    }
    return 0;
}
