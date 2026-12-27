#ifndef RSA_RUIJIE_H
#define RSA_RUIJIE_H

#include <stddef.h>

/*
 * Textbook RSA encryption matching Ruijie ePortal security.js:
 *   secret_bytes (big-endian integer m) -> c = m^e mod n -> lowercase hex left-padded to modulus width.
 * Supports up to 2048-bit modulus (256 bytes / 512 hex chars).
 * Returns 0 on success, non-zero on error.
 */
int ruijie_rsa_encrypt_hex(
    const char *secret,
    const char *e_hex,
    const char *n_hex,
    char *out_hex,
    size_t out_size
);

#endif /* RSA_RUIJIE_H */
