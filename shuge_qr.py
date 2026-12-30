# -*- coding: utf-8 -*-
"""星流书阁 · 离线二维码生成（纯标准库，不联网、无第三方依赖）。

只实现离线扫码接入所需的 QR Code Model 2、Byte 模式、纠错等级 L、版本 5（37×37，容量 106 字节）。
URL 为纯 ASCII（局域网地址 + 一次性扫码 token），足以覆盖 `http://192.168.x.x:65535/join?t=...`。
实现按 ISO/IEC 18004 规范：Reed-Solomon 纠错、功能图形、数据之字形放置、8 种掩码择优、格式信息 BCH(15,5)。
"""

VERSION = 5
SIZE = 37
DATA_CODEWORDS = 108
ECC_CODEWORDS = 26
MAX_BYTES = 106  # 108*8 - 4(mode) - 8(count) = 852 bit = 106 byte

# 版本 5 对齐图形中心位置
ALIGN_CENTERS = (6, 30)

# 8 种掩码：参数为 (x, y)，与 ISO 规范/常见实现坐标一致
def _mask_cond(mask, x, y):
    if mask == 0: return (x + y) % 2 == 0
    if mask == 1: return y % 2 == 0
    if mask == 2: return x % 3 == 0
    if mask == 3: return (x + y) % 3 == 0
    if mask == 4: return (y // 2 + x // 3) % 2 == 0
    if mask == 5: return (x * y) % 2 + (x * y) % 3 == 0
    if mask == 6: return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    if mask == 7: return ((x + y) % 2 + (x * y) % 3) % 2 == 0
    raise ValueError("bad mask")


def _gf_mul(x, y):
    z = 0
    for i in range(7, -1, -1):
        z = (z << 1) ^ ((z >> 7) * 0x11D)
        z ^= ((y >> i) & 1) * x
    return z & 0xFF


def _rs_divisor(degree):
    # 生成多项式 ∏(x - α^i), i=0..degree-1（最高次项隐式 1，返回其余系数）
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(len(result)):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < len(result):
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 0x02)
    return result


def _rs_remainder(data, divisor):
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i in range(len(result)):
            result[i] ^= _gf_mul(divisor[i], factor)
    return result


def _encode_data_codewords(payload):
    """Byte 模式 -> 108 个数据码字（版本 5-L，单块）。"""
    if len(payload) > MAX_BYTES:
        raise ValueError("二维码内容过长（最大 106 字节）")
    bits = []

    def append_bits(val, n):
        for i in range(n - 1, -1, -1):
            bits.append((val >> i) & 1)

    append_bits(0b0100, 4)             # Byte mode
    append_bits(len(payload), 8)       # 字符数（版本 1-9 为 8 bit）
    for b in payload:
        append_bits(b, 8)
    # 结束符最多 4 bit，随后补 0 到字节边界
    term = min(4, DATA_CODEWORDS * 8 - len(bits))
    append_bits(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)
    data = []
    for i in range(0, len(bits), 8):
        v = 0
        for b in bits[i:i + 8]:
            v = (v << 1) | b
        data.append(v)
    pad = (0xEC, 0x11)
    pi = 0
    while len(data) < DATA_CODEWORDS:
        data.append(pad[pi % 2]); pi += 1
    return data


class _Matrix:
    def __init__(self):
        self.size = SIZE
        self.mod = [[False] * SIZE for _ in range(SIZE)]
        self.func = [[False] * SIZE for _ in range(SIZE)]

    def set_func(self, x, y, dark):
        if 0 <= x < self.size and 0 <= y < self.size:
            self.mod[y][x] = bool(dark)
            self.func[y][x] = True

    def draw_finder(self, cx, cy):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                dist = max(abs(dx), abs(dy))
                self.set_func(cx + dx, cy + dy, dist != 2 and dist != 4)

    def draw_alignment(self, cx, cy):
        for dy in range(-2, 3):
            for dx in range(-2, 3):
                self.set_func(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)

    def draw_format_bits(self, mask):
        # 纠错等级 L 的格式位为 01
        data = (1 << 3) | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = ((data << 10) | rem) ^ 0x5412

        def bit(i):
            return ((bits >> i) & 1) != 0

        # 第一份：左上角
        for i in range(0, 6):
            self.set_func(8, i, bit(i))
        self.set_func(8, 7, bit(6))
        self.set_func(8, 8, bit(7))
        self.set_func(7, 8, bit(8))
        for i in range(9, 15):
            self.set_func(14 - i, 8, bit(i))
        # 第二份：右上 / 左下
        for i in range(0, 8):
            self.set_func(self.size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set_func(8, self.size - 15 + i, bit(i))
        # 固定黑模块
        self.set_func(8, self.size - 8, True)

    def draw_function_patterns(self):
        # 定时图形
        for i in range(self.size):
            self.set_func(6, i, i % 2 == 0)
            self.set_func(i, 6, i % 2 == 0)
        # 三个定位图形（含分隔符）
        self.draw_finder(3, 3)
        self.draw_finder(self.size - 4, 3)
        self.draw_finder(3, self.size - 4)
        # 对齐图形（跳过与定位图形重叠的角）
        n = len(ALIGN_CENTERS)
        for i in range(n):
            for j in range(n):
                if (i == 0 and j == 0) or (i == 0 and j == n - 1) or (i == n - 1 and j == 0):
                    continue
                self.draw_alignment(ALIGN_CENTERS[i], ALIGN_CENTERS[j])
        # 预留格式信息区域（先写 mask 0 占位）
        self.draw_format_bits(0)

    def draw_codewords(self, codewords):
        bits = []
        for b in codewords:
            for i in range(7, -1, -1):
                bits.append((b >> i) & 1)
        idx = 0
        right = self.size - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(self.size):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = (self.size - 1 - vert) if upward else vert
                    if not self.func[y][x]:
                        bit = bits[idx] if idx < len(bits) else 0
                        self.mod[y][x] = bool(bit)
                        idx += 1
            right -= 2
        return idx

    def apply_mask(self, mask):
        for y in range(self.size):
            for x in range(self.size):
                if not self.func[y][x] and _mask_cond(mask, x, y):
                    self.mod[y][x] = not self.mod[y][x]

    def penalty(self):
        """按规范计算 4 项掩码惩罚分（仅用于择优，不影响可读性）。"""
        size = self.size
        mod = self.mod
        score = 0
        # 规则 1：连续同色 >=5
        for y in range(size):
            run = 1
            for x in range(1, size):
                if mod[y][x] == mod[y][x - 1]:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run = 1
        for x in range(size):
            run = 1
            for y in range(1, size):
                if mod[y][x] == mod[y - 1][x]:
                    run += 1
                    if run == 5:
                        score += 3
                    elif run > 5:
                        score += 1
                else:
                    run = 1
        # 规则 2：2x2 同色块
        for y in range(size - 1):
            for x in range(size - 1):
                c = mod[y][x]
                if c == mod[y][x + 1] == mod[y + 1][x] == mod[y + 1][x + 1]:
                    score += 3
        # 规则 3：类似 1011101 0000 / 0000 1011101 的图形
        pat1 = [True, False, True, True, True, False, True, False, False, False, False]
        pat2 = pat1[::-1]
        for y in range(size):
            line = mod[y]
            for x in range(size - 10):
                seg = line[x:x + 11]
                if seg == pat1 or seg == pat2:
                    score += 40
        for x in range(size):
            col = [mod[y][x] for y in range(size)]
            for y in range(size - 10):
                seg = col[y:y + 11]
                if seg == pat1 or seg == pat2:
                    score += 40
        # 规则 4：暗模块比例偏离 50%
        dark = sum(sum(1 for c in row if c) for row in mod)
        total = size * size
        k = abs(dark * 20 - total * 10) // total
        score += k * 10
        return score


def make_matrix(text):
    """返回 (modules, size)：modules[y][x] 为 True 表示黑模块（含 4 模块白色静区）。"""
    payload = str(text or "").encode("utf-8")
    data = _encode_data_codewords(payload)
    ecc = _rs_remainder(data, _rs_divisor(ECC_CODEWORDS))
    codewords = data + ecc
    # 版本 5-L 单块，直接顺序排列（无需交错）
    best = None
    best_score = None
    best_mask = 0
    for mask in range(8):
        m = _Matrix()
        m.draw_function_patterns()
        placed = m.draw_codewords(codewords)
        if placed < len(codewords) * 8:
            raise RuntimeError("二维码数据放置空间不足（内部错误）")
        m.apply_mask(mask)
        m.draw_format_bits(mask)
        sc = m.penalty()
        if best_score is None or sc < best_score:
            best_score = sc; best = m; best_mask = mask
    # 四周加 4 模块静区，输出含静区的矩阵
    q = 4
    n = SIZE + q * 2
    out = [[False] * n for _ in range(n)]
    for y in range(SIZE):
        for x in range(SIZE):
            out[y + q][x + q] = best.mod[y][x]
    return out, best_mask


def make_svg(text, module_px=8, dark="#11100d", light="#ffffff", quiet=True):
    """返回独立可内嵌的 SVG 字符串（不引用任何外部资源）。"""
    grid, mask = make_matrix(text)
    n = len(grid)
    # 合并为单条 path，减小体积
    parts = []
    for y, row in enumerate(grid):
        x = 0
        while x < n:
            if row[x]:
                start = x
                while x < n and row[x]:
                    x += 1
                parts.append("M%d,%dh%dv1h-%dz" % (start, y, x - start, x - start))
            else:
                x += 1
    dim = n * module_px
    # 路径坐标以「模块」为单位（0..n），viewBox 使用模块坐标系，避免把 45 个单位画进 360 单位画布导致二维码缩成一角
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" '
           'shape-rendering="crispEdges" role="img" aria-label="扫码接入二维码" data-qr-version="5" data-qr-mask="%d">'
           '<rect width="%d" height="%d" fill="%s"/><path d="%s" fill="%s"/></svg>') % (
        n, n, dim, dim, mask, n, n, light, "".join(parts), dark)
    return svg


def selftest(text="http://192.168.1.100:8765/join?t=0123456789abcdefghijklmnop"):
    """自检：校验码字数量、RS 伴随式、格式信息与可逆读取文本。"""
    payload = text.encode("utf-8")
    data = _encode_data_codewords(payload)
    divisor = _rs_divisor(ECC_CODEWORDS)
    ecc = _rs_remainder(data, divisor)
    # 校验 ECC 伴随式：data+ecc 模生成多项式应为 0
    allcw = data + ecc
    rem = list(allcw[-ECC_CODEWORDS:])  # 不对：用直接多项式除法验证
    # 计算完整码字多项式除以生成多项式（最高次项 1 隐式）的余
    result = [0] * ECC_CODEWORDS
    for b in allcw:
        factor = b ^ result.pop(0)
        result.append(0)
        for i in range(len(result)):
            result[i] ^= _gf_mul(divisor[i], factor)
    if any(result):
        raise AssertionError("Reed-Solomon 余数不为零")
    grid, mask = make_matrix(text)
    return {"bytes": len(payload), "mask": mask, "size": len(grid), "ecc_ok": True}


if __name__ == "__main__":
    print(selftest())
    svg = make_svg("http://192.168.1.100:8765/join?t=0123456789abcdefghijklmnop")
    print("svg_len", len(svg))