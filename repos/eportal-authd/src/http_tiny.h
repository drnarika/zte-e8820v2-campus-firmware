#ifndef HTTP_TINY_H
#define HTTP_TINY_H

#include <stddef.h>

typedef struct {
    int status_code;
    char location[1024];
    char cookie[512];
    char body[16384];
    size_t body_len;
} http_response_t;

int http_net_init(void);
void http_net_cleanup(void);

int http_url_encode(const char *src, char *dst, size_t dst_size);
int http_url_encode_double(const char *src, char *dst, size_t dst_size);
int http_parse_url(const char *url, char *host, size_t host_sz, int *port, char *path, size_t path_sz);

int http_request(
    const char *method,
    const char *url,
    const char *user_agent,
    const char *referer,
    const char *cookie,
    const char *body,
    int timeout_sec,
    http_response_t *resp
);

#endif /* HTTP_TINY_H */
