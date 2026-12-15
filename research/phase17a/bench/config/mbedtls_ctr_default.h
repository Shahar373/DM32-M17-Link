/* Mbed TLS 3.6 research config: AES + CTR only, software tables in RAM (default). No AES-NI, no PSA, no RNG. */
#define MBEDTLS_AES_C
#define MBEDTLS_CIPHER_MODE_CTR
