/*
 * udb_json.c - tiny strict JSON reader (fixed pools, no heap, no libm).
 *
 * See udb_json.h for the supported grammar and limits. Only the reader is
 * needed by the firmware: responses and events are formatted directly by
 * udb_core.c from integers and fixed enum strings, never from raw host text.
 */
#include "udb_json.h"

#include <limits.h>
#include <string.h>

typedef struct {
    udb_json_doc_t *doc;
    const char *s;
    size_t len;
    size_t pos;
} udb_parser_t;

static int hex_digit(char c) {
    if (c >= '0' && c <= '9') {
        return c - '0';
    }
    if (c >= 'a' && c <= 'f') {
        return c - 'a' + 10;
    }
    if (c >= 'A' && c <= 'F') {
        return c - 'A' + 10;
    }
    return -1;
}

static void skip_ws(udb_parser_t *p) {
    while (p->pos < p->len) {
        char c = p->s[p->pos];
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n') {
            p->pos++;
        } else {
            break;
        }
    }
}

static int alloc_node(udb_parser_t *p, udb_json_type_t type) {
    if (p->doc->node_count >= UDB_JSON_MAX_NODES) {
        return -1;
    }
    int idx = (int)p->doc->node_count++;
    udb_json_node_t *n = &p->doc->nodes[idx];
    memset(n, 0, sizeof(*n));
    n->type = (uint8_t)type;
    n->first_child = -1;
    n->next_sibling = -1;
    n->key_off = -1;
    n->str_off = -1;
    return idx;
}

/* Append one decoded byte; always leaves room for a trailing NUL. */
static bool str_append(udb_parser_t *p, unsigned char byte) {
    if ((size_t)p->doc->str_len + 2 > UDB_JSON_STRBUF) {
        return false;
    }
    p->doc->strbuf[p->doc->str_len++] = (char)byte;
    return true;
}

static bool str_terminate(udb_parser_t *p) {
    if ((size_t)p->doc->str_len + 1 > UDB_JSON_STRBUF) {
        return false;
    }
    p->doc->strbuf[p->doc->str_len++] = '\0';
    return true;
}

static bool append_utf8(udb_parser_t *p, uint32_t cp) {
    if (cp < 0x80u) {
        return str_append(p, (unsigned char)cp);
    }
    if (cp < 0x800u) {
        return str_append(p, (unsigned char)(0xC0u | (cp >> 6))) &&
               str_append(p, (unsigned char)(0x80u | (cp & 0x3Fu)));
    }
    if (cp < 0x10000u) {
        return str_append(p, (unsigned char)(0xE0u | (cp >> 12))) &&
               str_append(p, (unsigned char)(0x80u | ((cp >> 6) & 0x3Fu))) &&
               str_append(p, (unsigned char)(0x80u | (cp & 0x3Fu)));
    }
    return str_append(p, (unsigned char)(0xF0u | (cp >> 18))) &&
           str_append(p, (unsigned char)(0x80u | ((cp >> 12) & 0x3Fu))) &&
           str_append(p, (unsigned char)(0x80u | ((cp >> 6) & 0x3Fu))) &&
           str_append(p, (unsigned char)(0x80u | (cp & 0x3Fu)));
}

static bool parse_hex4(udb_parser_t *p, uint32_t *out) {
    if (p->len - p->pos < 4) {
        return false;
    }
    uint32_t value = 0;
    for (int i = 0; i < 4; i++) {
        int d = hex_digit(p->s[p->pos + (size_t)i]);
        if (d < 0) {
            return false;
        }
        value = (value << 4) | (uint32_t)d;
    }
    p->pos += 4;
    *out = value;
    return true;
}

/*
 * Parse a quoted string starting at p->pos. On success returns the offset of
 * the decoded, NUL-terminated string in doc->strbuf; on failure returns -1.
 */
static int parse_string_token(udb_parser_t *p) {
    if (p->pos >= p->len || p->s[p->pos] != '"') {
        return -1;
    }
    p->pos++;
    if ((size_t)p->doc->str_len + 1 > UDB_JSON_STRBUF) {
        return -1;
    }
    int off = (int)p->doc->str_len;
    while (p->pos < p->len) {
        unsigned char c = (unsigned char)p->s[p->pos++];
        if (c == '"') {
            if (!str_terminate(p)) {
                return -1;
            }
            return off;
        }
        if (c < 0x20u) {
            return -1; /* raw control character */
        }
        if (c != '\\') {
            if (!str_append(p, c)) {
                return -1;
            }
            continue;
        }
        if (p->pos >= p->len) {
            return -1;
        }
        char esc = p->s[p->pos++];
        switch (esc) {
            case '"':
                if (!str_append(p, '"')) return -1;
                break;
            case '\\':
                if (!str_append(p, '\\')) return -1;
                break;
            case '/':
                if (!str_append(p, '/')) return -1;
                break;
            case 'b':
                if (!str_append(p, '\b')) return -1;
                break;
            case 'f':
                if (!str_append(p, '\f')) return -1;
                break;
            case 'n':
                if (!str_append(p, '\n')) return -1;
                break;
            case 'r':
                if (!str_append(p, '\r')) return -1;
                break;
            case 't':
                if (!str_append(p, '\t')) return -1;
                break;
            case 'u': {
                uint32_t cp = 0;
                if (!parse_hex4(p, &cp)) {
                    return -1;
                }
                if (cp >= 0xD800u && cp <= 0xDBFFu) {
                    /* High surrogate must be followed by \uXXXX low surrogate. */
                    if (p->len - p->pos < 2 || p->s[p->pos] != '\\' || p->s[p->pos + 1] != 'u') {
                        return -1;
                    }
                    p->pos += 2;
                    uint32_t lo = 0;
                    if (!parse_hex4(p, &lo) || lo < 0xDC00u || lo > 0xDFFFu) {
                        return -1;
                    }
                    cp = 0x10000u + ((cp - 0xD800u) << 10) + (lo - 0xDC00u);
                } else if (cp >= 0xDC00u && cp <= 0xDFFFu) {
                    return -1;
                }
                if (cp == 0) {
                    return -1; /* would truncate the C string */
                }
                if (!append_utf8(p, cp)) {
                    return -1;
                }
                break;
            }
            default:
                return -1;
        }
    }
    return -1; /* unterminated */
}

static int parse_number(udb_parser_t *p) {
    size_t start = p->pos;
    bool neg = false;
    bool is_float = false;
    bool overflow = false;
    uint64_t mag = 0;

    if (p->s[p->pos] == '-') {
        neg = true;
        p->pos++;
    }
    if (p->pos >= p->len) {
        return -1;
    }
    if (p->s[p->pos] == '0') {
        p->pos++;
    } else if (p->s[p->pos] >= '1' && p->s[p->pos] <= '9') {
        while (p->pos < p->len && p->s[p->pos] >= '0' && p->s[p->pos] <= '9') {
            uint64_t d = (uint64_t)(p->s[p->pos] - '0');
            if (mag > (UINT64_MAX - d) / 10u) {
                overflow = true;
            } else {
                mag = mag * 10u + d;
            }
            p->pos++;
        }
    } else {
        return -1;
    }
    if (p->pos < p->len && p->s[p->pos] == '.') {
        is_float = true;
        p->pos++;
        if (p->pos >= p->len || p->s[p->pos] < '0' || p->s[p->pos] > '9') {
            return -1;
        }
        while (p->pos < p->len && p->s[p->pos] >= '0' && p->s[p->pos] <= '9') {
            p->pos++;
        }
    }
    if (p->pos < p->len && (p->s[p->pos] == 'e' || p->s[p->pos] == 'E')) {
        is_float = true;
        p->pos++;
        if (p->pos < p->len && (p->s[p->pos] == '+' || p->s[p->pos] == '-')) {
            p->pos++;
        }
        if (p->pos >= p->len || p->s[p->pos] < '0' || p->s[p->pos] > '9') {
            return -1;
        }
        while (p->pos < p->len && p->s[p->pos] >= '0' && p->s[p->pos] <= '9') {
            p->pos++;
        }
    }

    int idx = alloc_node(p, is_float ? UDB_JSON_FLOAT : UDB_JSON_INT);
    if (idx < 0) {
        return -1;
    }
    if (!is_float) {
        if (overflow) {
            return -1;
        }
        if (neg) {
            const uint64_t limit = (uint64_t)INT64_MAX + 1u;
            if (mag > limit) {
                return -1;
            }
            p->doc->nodes[idx].ival = (mag == limit) ? INT64_MIN : -(int64_t)mag;
        } else {
            if (mag > (uint64_t)INT64_MAX) {
                return -1;
            }
            p->doc->nodes[idx].ival = (int64_t)mag;
        }
    }
    /* UDB_JSON_FLOAT only records the type; the protocol never needs its value. */
    (void)start;
    return idx;
}

static int parse_value(udb_parser_t *p, int depth);

static int parse_object(udb_parser_t *p, int depth) {
    int obj = alloc_node(p, UDB_JSON_OBJECT);
    if (obj < 0) {
        return -1;
    }
    p->pos++; /* '{' */
    skip_ws(p);
    if (p->pos < p->len && p->s[p->pos] == '}') {
        p->pos++;
        return obj;
    }
    int last = -1;
    for (;;) {
        skip_ws(p);
        if (p->pos >= p->len || p->s[p->pos] != '"') {
            return -1;
        }
        int key_off = parse_string_token(p);
        if (key_off < 0) {
            return -1;
        }
        skip_ws(p);
        if (p->pos >= p->len || p->s[p->pos] != ':') {
            return -1;
        }
        p->pos++;
        int child = parse_value(p, depth + 1);
        if (child < 0) {
            return -1;
        }
        p->doc->nodes[child].key_off = (int16_t)key_off;
        if (last < 0) {
            p->doc->nodes[obj].first_child = (int16_t)child;
        } else {
            p->doc->nodes[last].next_sibling = (int16_t)child;
        }
        last = child;
        skip_ws(p);
        if (p->pos >= p->len) {
            return -1;
        }
        if (p->s[p->pos] == ',') {
            p->pos++;
            continue;
        }
        if (p->s[p->pos] == '}') {
            p->pos++;
            return obj;
        }
        return -1;
    }
}

static int parse_array(udb_parser_t *p, int depth) {
    int arr = alloc_node(p, UDB_JSON_ARRAY);
    if (arr < 0) {
        return -1;
    }
    p->pos++; /* '[' */
    skip_ws(p);
    if (p->pos < p->len && p->s[p->pos] == ']') {
        p->pos++;
        return arr;
    }
    int last = -1;
    for (;;) {
        int child = parse_value(p, depth + 1);
        if (child < 0) {
            return -1;
        }
        if (last < 0) {
            p->doc->nodes[arr].first_child = (int16_t)child;
        } else {
            p->doc->nodes[last].next_sibling = (int16_t)child;
        }
        last = child;
        skip_ws(p);
        if (p->pos >= p->len) {
            return -1;
        }
        if (p->s[p->pos] == ',') {
            p->pos++;
            continue;
        }
        if (p->s[p->pos] == ']') {
            p->pos++;
            return arr;
        }
        return -1;
    }
}

static int parse_literal(udb_parser_t *p, const char *word, udb_json_type_t type, int64_t ival) {
    size_t n = strlen(word);
    if (p->len - p->pos < n || memcmp(p->s + p->pos, word, n) != 0) {
        return -1;
    }
    p->pos += n;
    int idx = alloc_node(p, type);
    if (idx < 0) {
        return -1;
    }
    p->doc->nodes[idx].ival = ival;
    return idx;
}

static int parse_value(udb_parser_t *p, int depth) {
    if (depth > UDB_JSON_MAX_DEPTH) {
        return -1;
    }
    skip_ws(p);
    if (p->pos >= p->len) {
        return -1;
    }
    char c = p->s[p->pos];
    switch (c) {
        case '{':
            return parse_object(p, depth);
        case '[':
            return parse_array(p, depth);
        case '"': {
            int idx = alloc_node(p, UDB_JSON_STRING);
            if (idx < 0) {
                return -1;
            }
            int off = parse_string_token(p);
            if (off < 0) {
                return -1;
            }
            p->doc->nodes[idx].str_off = (int16_t)off;
            return idx;
        }
        case 't':
            return parse_literal(p, "true", UDB_JSON_BOOL, 1);
        case 'f':
            return parse_literal(p, "false", UDB_JSON_BOOL, 0);
        case 'n':
            return parse_literal(p, "null", UDB_JSON_NULL, 0);
        default:
            if (c == '-' || (c >= '0' && c <= '9')) {
                return parse_number(p);
            }
            return -1;
    }
}

bool udb_json_parse(udb_json_doc_t *doc, const char *text, size_t len) {
    if (doc == NULL || text == NULL) {
        return false;
    }
    memset(doc, 0, sizeof(*doc));
    doc->root = -1;

    udb_parser_t p;
    p.doc = doc;
    p.s = text;
    p.len = len;
    p.pos = 0;

    skip_ws(&p);
    if (p.pos >= p.len) {
        return false;
    }
    int root = parse_value(&p, 0);
    if (root < 0) {
        return false;
    }
    skip_ws(&p);
    if (p.pos != p.len) {
        return false;
    }
    doc->root = (int16_t)root;
    return true;
}

udb_json_type_t udb_json_node_type(const udb_json_doc_t *doc, int node) {
    if (doc == NULL || node < 0 || node >= (int)doc->node_count) {
        return UDB_JSON_NULL;
    }
    return (udb_json_type_t)doc->nodes[node].type;
}

int udb_json_root(const udb_json_doc_t *doc) {
    return (doc == NULL) ? -1 : (int)doc->root;
}

int udb_json_get_node(const udb_json_doc_t *doc, int obj, const char *key) {
    if (doc == NULL || key == NULL || obj < 0 || obj >= (int)doc->node_count) {
        return -1;
    }
    if (doc->nodes[obj].type != UDB_JSON_OBJECT) {
        return -1;
    }
    for (int child = doc->nodes[obj].first_child; child >= 0;
         child = doc->nodes[child].next_sibling) {
        if (doc->nodes[child].key_off >= 0 &&
            strcmp(doc->strbuf + doc->nodes[child].key_off, key) == 0) {
            return child;
        }
    }
    return -1;
}

udb_json_status_t udb_json_get_int(const udb_json_doc_t *doc, int obj, const char *key,
                                   int64_t *out) {
    int node = udb_json_get_node(doc, obj, key);
    if (node < 0) {
        return UDB_JSON_MISSING;
    }
    if (doc->nodes[node].type != UDB_JSON_INT) {
        return UDB_JSON_WRONG_TYPE;
    }
    if (out != NULL) {
        *out = doc->nodes[node].ival;
    }
    return UDB_JSON_FOUND;
}

udb_json_status_t udb_json_get_bool(const udb_json_doc_t *doc, int obj, const char *key,
                                    bool *out) {
    int node = udb_json_get_node(doc, obj, key);
    if (node < 0) {
        return UDB_JSON_MISSING;
    }
    if (doc->nodes[node].type != UDB_JSON_BOOL) {
        return UDB_JSON_WRONG_TYPE;
    }
    if (out != NULL) {
        *out = doc->nodes[node].ival != 0;
    }
    return UDB_JSON_FOUND;
}

udb_json_status_t udb_json_get_string(const udb_json_doc_t *doc, int obj, const char *key,
                                      const char **out) {
    int node = udb_json_get_node(doc, obj, key);
    if (node < 0) {
        return UDB_JSON_MISSING;
    }
    if (doc->nodes[node].type != UDB_JSON_STRING) {
        return UDB_JSON_WRONG_TYPE;
    }
    if (out != NULL) {
        *out = doc->strbuf + doc->nodes[node].str_off;
    }
    return UDB_JSON_FOUND;
}

int udb_json_array_len(const udb_json_doc_t *doc, int arr) {
    if (doc == NULL || arr < 0 || arr >= (int)doc->node_count ||
        doc->nodes[arr].type != UDB_JSON_ARRAY) {
        return -1;
    }
    int count = 0;
    for (int child = doc->nodes[arr].first_child; child >= 0;
         child = doc->nodes[child].next_sibling) {
        count++;
    }
    return count;
}

int udb_json_array_get(const udb_json_doc_t *doc, int arr, int index) {
    if (doc == NULL || index < 0 || arr < 0 || arr >= (int)doc->node_count ||
        doc->nodes[arr].type != UDB_JSON_ARRAY) {
        return -1;
    }
    int i = 0;
    for (int child = doc->nodes[arr].first_child; child >= 0;
         child = doc->nodes[child].next_sibling, i++) {
        if (i == index) {
            return child;
        }
    }
    return -1;
}

const char *udb_json_node_string(const udb_json_doc_t *doc, int node) {
    if (doc == NULL || node < 0 || node >= (int)doc->node_count ||
        doc->nodes[node].type != UDB_JSON_STRING) {
        return NULL;
    }
    return doc->strbuf + doc->nodes[node].str_off;
}
