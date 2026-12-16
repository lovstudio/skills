#pragma once
#include <stdint.h>
#include <stdbool.h>
#include <sys/types.h>

typedef struct {
    uint64_t inode;
    int64_t allocated, logical;
    bool folder, linked;
} Item;
typedef struct {
    int64_t allocated, logical, files, skipped, compressed;
    int error;
} Summary;
typedef void (*Visitor)(void *, const char *, Item);
// Non-recursive. Unlinked regular files are counted without allocating paths.
Summary enumerateItems(const char *path, dev_t device, bool includeFiles, void *state, Visitor visit);
