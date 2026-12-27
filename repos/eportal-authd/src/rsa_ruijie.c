#include "rsa_ruijie.h"

#include <ctype.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

/* Support up to 2048-bit modulus; intermediate product up to 4096 bits (128 limbs + margin) */
#define MPI_LIMBS 136

typedef struct {
    uint32_t d[MPI_LIMBS]; /* little-endian 32-bit limbs */
    int n;                 /* number of active limbs */
} mpi_t;

static void mpi_zero(mpi_t *a) {
    memset(a->d, 0, sizeof(a->d));
    a->n = 0;
}

static void mpi_trim(mpi_t *a) {
    while (a->n > 0 && a->d[a->n - 1] == 0) {
        a->n--;
    }
}

static int mpi_cmp(const mpi_t *a, const mpi_t *b) {
    if (a->n != b->n) return (a->n > b->n) ? 1 : -1;
    for (int i = a->n - 1; i >= 0; i--) {
        if (a->d[i] != b->d[i]) return (a->d[i] > b->d[i]) ? 1 : -1;
    }
    return 0;
}

static int mpi_bitlen(const mpi_t *a) {
    if (a->n == 0) return 0;
    uint32_t top = a->d[a->n - 1];
    int bits = (a->n - 1) * 32;
    while (top) {
        bits++;
        top >>= 1;
    }
    return bits;
}

static int mpi_get_bit(const mpi_t *a, int bit) {
    int idx = bit / 32;
    int off = bit % 32;
    if (idx < 0 || idx >= a->n) return 0;
    return (int)((a->d[idx] >> off) & 1U);
}

static void mpi_shl1(mpi_t *a) {
    uint32_t carry = 0;
    for (int i = 0; i < a->n; i++) {
        uint32_t next = a->d[i] >> 31;
        a->d[i] = (a->d[i] << 1) | carry;
        carry = next;
    }
    if (carry && a->n < MPI_LIMBS) {
        a->d[a->n++] = carry;
    }
}

static void mpi_sub_inplace(mpi_t *a, const mpi_t *b) {
    uint64_t borrow = 0;
    for (int i = 0; i < a->n; i++) {
        uint64_t av = a->d[i];
        uint64_t bv = (i < b->n) ? b->d[i] : 0;
        uint64_t sub = bv + borrow;
        if (av >= sub) {
            a->d[i] = (uint32_t)(av - sub);
            borrow = 0;
        } else {
            a->d[i] = (uint32_t)((1ULL << 32) + av - sub);
            borrow = 1;
        }
    }
    mpi_trim(a);
}

static void mpi_mod(mpi_t *rem, const mpi_t *a, const mpi_t *m) {
    mpi_zero(rem);
    if (m->n == 0) return;
    int bits = mpi_bitlen(a);
    for (int i = bits - 1; i >= 0; i--) {
        mpi_shl1(rem);
        if (mpi_get_bit(a, i)) {
            if (rem->n == 0) rem->n = 1;
            rem->d[0] |= 1U;
        }
        if (mpi_cmp(rem, m) >= 0) {
            mpi_sub_inplace(rem, m);
        }
    }
    mpi_trim(rem);
}

static int mpi_mul_mod(mpi_t *out, const mpi_t *a, const mpi_t *b, const mpi_t *m) {
    mpi_t prod;
    mpi_zero(&prod);
    if (a->n + b->n > MPI_LIMBS) return -1;
    for (int i = 0; i < a->n; i++) {
        uint64_t carry = 0;
        for (int j = 0; j < b->n; j++) {
            uint64_t cur = (uint64_t)prod.d[i + j] + (uint64_t)a->d[i] * (uint64_t)b->d[j] + carry;
            prod.d[i + j] = (uint32_t)(cur & 0xFFFFFFFFULL);
            carry = cur >> 32;
        }
        int k = i + b->n;
        while (carry && k < MPI_LIMBS) {
            uint64_t cur = (uint64_t)prod.d[k] + carry;
            prod.d[k] = (uint32_t)(cur & 0xFFFFFFFFULL);
            carry = cur >> 32;
            k++;
        }
    }
    prod.n = a->n + b->n;
    if (prod.n > MPI_LIMBS) prod.n = MPI_LIMBS;
    mpi_trim(&prod);
    mpi_mod(out, &prod, m);
    return 0;
}

static int hex_val(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int mpi_from_bytes_be(mpi_t *a, const uint8_t *buf, size_t len) {
    mpi_zero(a);
    if (len == 0) return 0;
    size_t limbs = (len + 3) / 4;
    if (limbs > MPI_LIMBS / 2) return -1;
    for (size_t i = 0; i < len; i++) {
        size_t rev = len - 1 - i;
        size_t limb_idx = rev / 4;
        size_t shift = (rev % 4) * 8;
        a->d[limb_idx] |= ((uint32_t)buf[i]) << shift;
    }
    a->n = (int)limbs;
    mpi_trim(a);
    return 0;
}

static int mpi_from_hex(mpi_t *a, const char *hex) {
    if (!hex || !*hex) return -1;
    size_t slen = strlen(hex);
    if (slen > 512) return -1;
    uint8_t bytes[256];
    size_t nbytes = (slen + 1) / 2;
    size_t hi = 0;
    size_t bi = 0;
    if (slen % 2 == 1) {
        int v = hex_val(hex[hi++]);
        if (v < 0) return -1;
        bytes[bi++] = (uint8_t)v;
    }
    while (hi < slen) {
        int h = hex_val(hex[hi++]);
        int l = hex_val(hex[hi++]);
        if (h < 0 || l < 0) return -1;
        bytes[bi++] = (uint8_t)((h << 4) | l);
    }
    return mpi_from_bytes_be(a, bytes, nbytes);
}

static int mpi_to_hex_padded(const mpi_t *a, size_t hex_width, char *out, size_t out_size) {
    static const char lut[] = "0123456789abcdef";
    if (hex_width + 1 > out_size) return -1;
    memset(out, '0', hex_width);
    out[hex_width] = '\0';

    size_t total_bytes = hex_width / 2;
    for (size_t i = 0; i < total_bytes; i++) {
        size_t limb_idx = i / 4;
        size_t shift = (i % 4) * 8;
        uint8_t byte = (limb_idx < (size_t)a->n) ? (uint8_t)((a->d[limb_idx] >> shift) & 0xFFU) : 0;
        size_t pos = hex_width - 2 * (i + 1);
        out[pos] = lut[byte >> 4];
        out[pos + 1] = lut[byte & 0x0F];
    }
    return 0;
}

int ruijie_rsa_encrypt_hex(
    const char *secret,
    const char *e_hex,
    const char *n_hex,
    char *out_hex,
    size_t out_size
) {
    if (!secret || !e_hex || !n_hex || !out_hex) return -1;

    mpi_t m, e, n, base, res, tmp;
    if (mpi_from_bytes_be(&m, (const uint8_t *)secret, strlen(secret)) != 0) return -2;
    if (mpi_from_hex(&e, e_hex) != 0) return -3;
    if (mpi_from_hex(&n, n_hex) != 0 || n.n == 0) return -4;

    /* Check secret integer fits in modulus */
    if (mpi_cmp(&m, &n) >= 0) return -5;

    mpi_mod(&base, &m, &n);
    mpi_zero(&res);
    res.d[0] = 1;
    res.n = 1;

    int ebits = mpi_bitlen(&e);
    for (int i = 0; i < ebits; i++) {
        if (mpi_get_bit(&e, i)) {
            if (mpi_mul_mod(&tmp, &res, &base, &n) != 0) return -6;
            res = tmp;
        }
        if (i + 1 < ebits) {
            if (mpi_mul_mod(&tmp, &base, &base, &n) != 0) return -6;
            base = tmp;
        }
    }

    size_t mod_bytes = (strlen(n_hex) + 1) / 2;
    size_t hex_width = mod_bytes * 2;
    return mpi_to_hex_padded(&res, hex_width, out_hex, out_size);
}
