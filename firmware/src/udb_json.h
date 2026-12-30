/*
 * udb_json.h - tiny, dependency-free JSON reader for UDB-CTL requests.
 *
 * This is deliberately NOT a general-purpose JSON library. It parses a single
 * JSON value into a fixed-size node pool using no heap allocation, and provides
 * typed lookup helpers. It is strict about JSON syntax (trailing commas,
 * comments, single quotes, NaN, leading zeros, etc. are rejected), which keeps
 * malformed host input from being interpreted as commands.
 *
 * Limits (compile-time):
 *   - UDB_JSON_MAX_NODES values/scalars per document (keys share the value node)
 *   - UDB_JSON_STRBUF    total decoded string bytes, including NUL terminators
 *   - UDB_JSON_MAX_DEPTH maximum container nesting
 *
 * Numbers: JSON integers become UDB_JSON_INT when they fit in int64_t.
 * Fractions / exponents become UDB_JSON_FLOAT and are rejected by the integer
 * getters (the UDB-CTL subset uses integer milli-units only). U+0000 inside a
 * string is rejected because stored strings are C strings.
 */
#ifndef UDB_JSON_H
#define UDB_JSON_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define UDB_JSON_MAX_NODES 48
#define UDB_JSON_STRBUF 384
#define UDB_JSON_MAX_DEPTH 8

typedef enum {
    UDB_JSON_NULL = 0,
    UDB_JSON_BOOL,
    UDB_JSON_INT,
    UDB_JSON_FLOAT,
    UDB_JSON_STRING,
    UDB_JSON_ARRAY,
    UDB_JSON_OBJECT
} udb_json_type_t;

/* Field lookup result. */
typedef enum {
    UDB_JSON_FOUND = 0,
    UDB_JSON_MISSING = 1,
    UDB_JSON_WRONG_TYPE = 2
} udb_json_status_t;

typedef struct {
    uint8_t type;          /* udb_json_type_t */
    int16_t first_child;   /* first child node, or -1 */
    int16_t next_sibling;  /* next sibling node, or -1 */
    int16_t key_off;       /* string-buffer offset of object key, or -1 */
    int16_t str_off;       /* string-buffer offset of string value, or -1 */
    int64_t ival;          /* value for UDB_JSON_INT / UDB_JSON_BOOL */
} udb_json_node_t;

typedef struct {
    udb_json_node_t nodes[UDB_JSON_MAX_NODES];
    uint16_t node_count;
    uint16_t str_len;
    int16_t root;
    char strbuf[UDB_JSON_STRBUF];
} udb_json_doc_t;

/*
 * Parse exactly one JSON value from text[0..len). Leading/trailing JSON
 * whitespace is allowed. Returns true on success and sets doc->root.
 * On failure the document contents are undefined and must not be queried.
 */
bool udb_json_parse(udb_json_doc_t *doc, const char *text, size_t len);

/* Type of a node, or UDB_JSON_NULL for an invalid node index. */
udb_json_type_t udb_json_node_type(const udb_json_doc_t *doc, int node);

/* Root node index (>= 0 after a successful parse). */
int udb_json_root(const udb_json_doc_t *doc);

/*
 * Raw child lookup in an object. Returns the child node index, or -1 if the
 * node is not an object or the key is not present. With duplicate keys the
 * first occurrence wins.
 */
int udb_json_get_node(const udb_json_doc_t *doc, int obj, const char *key);

/*
 * Typed field getters. Return UDB_JSON_FOUND and write *out on success,
 * UDB_JSON_MISSING when the key is absent, or UDB_JSON_WRONG_TYPE when the
 * value has another JSON type (or the parent is not an object).
 */
udb_json_status_t udb_json_get_int(const udb_json_doc_t *doc, int obj, const char *key,
                                   int64_t *out);
udb_json_status_t udb_json_get_bool(const udb_json_doc_t *doc, int obj, const char *key,
                                    bool *out);
udb_json_status_t udb_json_get_string(const udb_json_doc_t *doc, int obj, const char *key,
                                      const char **out);

/* Array helpers. Length is -1 when node is not an array; get returns -1. */
int udb_json_array_len(const udb_json_doc_t *doc, int arr);
int udb_json_array_get(const udb_json_doc_t *doc, int arr, int index);

/* Decoded C string for a string node, or NULL if the node is not a string. */
const char *udb_json_node_string(const udb_json_doc_t *doc, int node);

#endif /* UDB_JSON_H */
