"""Minimal pure-Python Parquet reader (flat schemas, SNAPPY/UNCOMPRESSED,
PLAIN / dictionary encodings, data page v1 and v2).

Used because pyarrow is not available in this environment. Reads the
files written by Blue's pipeline (pandas + pyarrow defaults).
"""
import struct
import sys

import pandas as pd


# ---------------- snappy ----------------
def snappy_decompress(buf):
    pos, shift, n = 0, 0, 0
    while True:
        b = buf[pos]; pos += 1
        n |= (b & 0x7F) << shift
        if b < 0x80:
            break
        shift += 7
    out = bytearray()
    L = len(buf)
    while pos < L:
        tag = buf[pos]; pos += 1
        t = tag & 3
        if t == 0:
            ln = tag >> 2
            if ln >= 60:
                nb = ln - 59
                ln = int.from_bytes(buf[pos:pos + nb], 'little'); pos += nb
            ln += 1
            out += buf[pos:pos + ln]; pos += ln
            continue
        if t == 1:
            ln = ((tag >> 2) & 7) + 4
            off = ((tag >> 5) << 8) | buf[pos]; pos += 1
        elif t == 2:
            ln = (tag >> 2) + 1
            off = int.from_bytes(buf[pos:pos + 2], 'little'); pos += 2
        else:
            ln = (tag >> 2) + 1
            off = int.from_bytes(buf[pos:pos + 4], 'little'); pos += 4
        start = len(out) - off
        for i in range(ln):
            out.append(out[start + i])
    assert len(out) == n, (len(out), n)
    return bytes(out)


# ---------------- thrift compact ----------------
class TReader:
    def __init__(self, buf, pos=0):
        self.b, self.p = buf, pos

    def varint(self):
        r = s = 0
        while True:
            x = self.b[self.p]; self.p += 1
            r |= (x & 0x7F) << s
            if x < 0x80:
                return r
            s += 7

    def zz(self):
        v = self.varint()
        return (v >> 1) ^ -(v & 1)

    def read_val(self, t):
        if t in (1, 2):
            return t == 1
        if t == 3:
            v = self.b[self.p]; self.p += 1
            return v
        if t in (4, 5, 6):
            return self.zz()
        if t == 7:
            v = struct.unpack('<d', self.b[self.p:self.p + 8])[0]; self.p += 8
            return v
        if t == 8:
            n = self.varint(); v = self.b[self.p:self.p + n]; self.p += n
            return v
        if t in (9, 10):
            h = self.b[self.p]; self.p += 1
            n = h >> 4
            et = h & 0x0F
            if n == 15:
                n = self.varint()
            out = []
            for _ in range(n):
                if et in (1, 2):
                    v = self.b[self.p] == 1; self.p += 1
                    out.append(v)
                else:
                    out.append(self.read_val(et))
            return out
        if t == 12:
            return self.struct()
        raise ValueError('thrift type %d' % t)

    def struct(self):
        d, fid = {}, 0
        while True:
            h = self.b[self.p]; self.p += 1
            if h == 0:
                return d
            t = h & 0x0F
            delta = h >> 4
            fid = fid + delta if delta else self.zz()
            d[fid] = self.read_val(t)


# ---------------- encodings ----------------
def rle_bitpacked(buf, pos, end, bw, count):
    out = []
    bytew = (bw + 7) // 8
    while len(out) < count and pos < end:
        h = 0; s = 0
        while True:
            x = buf[pos]; pos += 1
            h |= (x & 0x7F) << s
            if x < 0x80:
                break
            s += 7
        if h & 1:
            groups = h >> 1
            nbytes = groups * bw
            bits = int.from_bytes(buf[pos:pos + nbytes], 'little'); pos += nbytes
            mask = (1 << bw) - 1
            for i in range(groups * 8):
                out.append((bits >> (i * bw)) & mask)
        else:
            run = h >> 1
            v = int.from_bytes(buf[pos:pos + bytew], 'little'); pos += bytew
            out.extend([v] * run)
    return out[:count], pos


def plain(buf, ptype, n, type_len=None):
    if ptype == 0:  # BOOLEAN
        bits = int.from_bytes(buf[:(n + 7) // 8], 'little')
        return [bool((bits >> i) & 1) for i in range(n)]
    if ptype == 1:
        return list(struct.unpack('<%di' % n, buf[:4 * n]))
    if ptype == 2:
        return list(struct.unpack('<%dq' % n, buf[:8 * n]))
    if ptype == 4:
        return list(struct.unpack('<%df' % n, buf[:4 * n]))
    if ptype == 5:
        return list(struct.unpack('<%dd' % n, buf[:8 * n]))
    if ptype == 6:
        out, p = [], 0
        for _ in range(n):
            ln = struct.unpack('<I', buf[p:p + 4])[0]; p += 4
            out.append(buf[p:p + ln].decode('utf-8')); p += ln
        return out
    raise ValueError('ptype %d' % ptype)


def read_parquet(path):
    data = open(path, 'rb').read()
    flen = struct.unpack('<I', data[-8:-4])[0]
    meta = TReader(data, len(data) - 8 - flen).struct()
    schema = meta[2]
    leaves = [s for s in schema[1:] if 5 not in s or s.get(5, 0) == 0]
    cols = {}
    for rg in meta[4]:
        for leaf, cc in zip(leaves, rg[1]):
            name = leaf[4].decode()
            optional = leaf.get(3, 0) == 1
            ptype = leaf.get(1)
            md = cc[3]
            codec = md.get(4, 0)
            nvals = md[5]
            start = md.get(11) if md.get(11) is not None else md[9]
            pos = start
            dictionary = None
            vals = []
            got = 0
            while got < nvals:
                r = TReader(data, pos)
                ph = r.struct()
                pos = r.p
                ptyp, usize, csize = ph[1], ph[2], ph[3]
                raw = data[pos:pos + csize]; pos += csize
                if ptyp == 2:  # dictionary page
                    page = snappy_decompress(raw) if codec == 1 else raw
                    dictionary = plain(page, ptype, ph[7][1])
                    continue
                if ptyp == 0:  # data page v1
                    page = snappy_decompress(raw) if codec == 1 else raw
                    dh = ph[5]
                    n = dh[1]; enc = dh[2]
                    p = 0
                    if optional:
                        ln = struct.unpack('<I', page[:4])[0]
                        defs, _ = rle_bitpacked(page, 4, 4 + ln, 1, n)
                        p = 4 + ln
                    else:
                        defs = [1] * n
                    body = page[p:]
                elif ptyp == 3:  # data page v2
                    dh = ph[8]
                    n = dh[1]; enc = dh[4]
                    dl = dh[5]; rl = dh.get(6, 0)
                    lv = raw[:rl + dl]
                    if optional and dl:
                        defs, _ = rle_bitpacked(lv, rl, rl + dl, 1, n)
                    else:
                        defs = [1] * n
                    rest = raw[rl + dl:]
                    compressed = dh.get(7, True)
                    body = snappy_decompress(rest) if (codec == 1 and compressed) else rest
                else:
                    continue
                k = sum(defs)
                if enc in (2, 8):
                    bw = body[0]
                    idx, _ = rle_bitpacked(body, 1, len(body), bw, k)
                    present = [dictionary[i] for i in idx]
                else:
                    present = plain(body, ptype, k)
                it = iter(present)
                vals.extend(next(it) if d else None for d in defs)
                got += n
            cols.setdefault(name, []).extend(vals)
    df = pd.DataFrame(cols)
    for leaf in leaves:
        name = leaf[4].decode()
        lt = leaf.get(10)
        conv = leaf.get(6)
        if lt and 8 in lt or conv in (9, 10):
            unit = 'us'
            if lt and 8 in lt:
                u = lt[8].get(2, {})
                unit = 'ms' if 1 in u else 'us' if 2 in u else 'ns'
            elif conv == 9:
                unit = 'ms'
            df[name] = pd.to_datetime(df[name], unit=unit)
        elif (lt and 6 in lt) or conv == 6:
            df[name] = pd.to_datetime(df[name], unit='D')
    return df


if __name__ == '__main__':
    d = read_parquet(sys.argv[1])
    print(d.shape)
    print(d.head())
    print(d.dtypes)
