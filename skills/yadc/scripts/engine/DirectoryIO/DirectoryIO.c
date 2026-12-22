#include "DirectoryIO.h"
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#include <string.h>
#include <stddef.h>
#include <sys/attr.h>
#include <sys/vnode.h>

static void collect(Summary *out, const char *name, Item entry, bool compressed,
                    bool all, void *ctx, Visitor visit) {
    if (!entry.folder) {
        out->files++;
        if (compressed) out->compressed++;
        if (!entry.linked) {
            out->allocated += entry.allocated;
            out->logical += entry.logical;
            if (!all) return;
        }
    }
    visit(ctx, name, entry);
}

// FSOPT_PACK_INVAL_ATTRS preserves the requested offsets even for directories.
// Darwin packs attributes on four-byte boundaries, not the native ABI.
#pragma pack(push, 4)
typedef struct {
    uint32_t length;
    attribute_set_t returned;
    uint32_t error;
    attrreference_t name;
    dev_t device;
    fsobj_type_t type;
    uint32_t flags;
    uint64_t inode;
    uint32_t links;
    off_t logical, allocated;
} Record;
#pragma pack(pop)

static void single(int fd, const char *name, dev_t device, Summary *out, bool all, void *ctx, Visitor visit) {
    struct stat st;
    if (fstatat(fd, name, &st, AT_SYMLINK_NOFOLLOW) < 0) {out->skipped++; return;}
    if (device != st.st_dev || (!S_ISREG(st.st_mode) && !S_ISDIR(st.st_mode))) return;
    Item entry = { st.st_ino, st.st_blocks * 512, st.st_size, S_ISDIR(st.st_mode), st.st_nlink > 1 };
    collect(out, name, entry, st.st_flags & UF_COMPRESSED, all, ctx, visit);
}

Summary enumerateItems(const char *path, dev_t device, bool all, void *ctx, Visitor visit) {
    Summary out = {0};
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_DIRECTORY | O_NOFOLLOW_ANY);
    if (fd < 0) {out.error = errno; return out;}
    struct stat st;
    if (fstat(fd, &st) != 0 || st.st_dev != device) {
        out.error = EXDEV; close(fd); return out;
    }
    // Enumerating a placeholder can wait indefinitely for its file provider.
    if (st.st_flags & SF_DATALESS) {
        out.error = ENODATA; close(fd); return out;
    }
    const uint32_t common = ATTR_CMN_NAME | ATTR_CMN_DEVID | ATTR_CMN_OBJTYPE | ATTR_CMN_FLAGS | ATTR_CMN_FILEID;
    const uint32_t file = ATTR_FILE_LINKCOUNT | ATTR_FILE_TOTALSIZE | ATTR_FILE_ALLOCSIZE;
    struct attrlist attrs = { .bitmapcount = ATTR_BIT_MAP_COUNT,
        .commonattr = common | ATTR_CMN_RETURNED_ATTRS | ATTR_CMN_ERROR, .fileattr = file };
    unsigned char buffer[32768] __attribute__((aligned(8)));
    bool first = true;
    for (;;) {
        int n = getattrlistbulk(fd, &attrs, buffer, sizeof(buffer), FSOPT_PACK_INVAL_ATTRS);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0 && first) {
            DIR *dir = fdopendir(fd);
            if (dir) {
                for (;;) {
                    errno = 0;
                    struct dirent *p = readdir(dir);
                    if (!p) {out.error = errno; break;}
                    if (strcmp(p->d_name,".") && strcmp(p->d_name,".."))
                        single(fd, p->d_name, device, &out, all, ctx, visit);
                }
                closedir(dir); return out;
            }
        }
        if (n <= 0) {if (n < 0) out.error = errno; break;}
        first = false;
        unsigned char *at = buffer;
        for (int i=0; i<n; ++i) {
            Record *r = (Record*)at;
            size_t header = offsetof(Record, links);
            if (at + header > buffer + sizeof(buffer) || r->length < header ||
                r->length > (size_t)(buffer + sizeof(buffer) - at)) {
                out.error = EIO; close(fd); return out;
            }
            at += r->length;
            if (!(r->returned.commonattr & ATTR_CMN_NAME)) {out.skipped++; continue;}
            int64_t offset = (int64_t)offsetof(Record, name) + r->name.attr_dataoffset;
            if (offset < (int64_t)header || offset + r->name.attr_length > r->length ||
                r->name.attr_length == 0) {out.skipped++; continue;}
            const char *name = (const char *)r + offset;
            if (((r->returned.commonattr & ATTR_CMN_ERROR) && r->error) ||
                (r->returned.commonattr & common) != common ||
                (r->type == VREG && (offset < sizeof(*r) || (r->returned.fileattr & file) != file))) {
                single(fd, name, device, &out, all, ctx, visit); continue;
            }
            if (r->device != device || (r->type != VDIR && r->type != VREG)) continue;
            Item item = { .inode = r->inode, .folder = r->type == VDIR };
            if (!item.folder) {
                item.allocated = r->allocated;
                item.logical = r->logical;
                item.linked = r->links > 1;
            }
            collect(&out, name, item, r->flags & UF_COMPRESSED, all, ctx, visit);
        }
    }
    close(fd);
    return out;
}
