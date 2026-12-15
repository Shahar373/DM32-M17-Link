/* Mbed TLS 3.6 research config: AES + CTR only, tables in flash (ROM_TABLES), one table set (FEWER_TABLES),
 * encryption only (CTR needs no AES decryption). */
#define MBEDTLS_AES_C
#define MBEDTLS_CIPHER_MODE_CTR
#define MBEDTLS_AES_ROM_TABLES
#define MBEDTLS_AES_FEWER_TABLES
#define MBEDTLS_BLOCK_CIPHER_NO_DECRYPT
