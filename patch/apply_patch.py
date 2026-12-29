# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
import os, pathlib, struct, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import build_patch as bp

GAME = bp.GAME
ORIG = bp.ORIG


def raw_text(va):
    assert bp.TEXT_VA <= va < bp.TEXT_VA + 0x85000, hex(va)
    return va - bp.TEXT_VA + bp.TEXT_RAW


def raw_data1(va):
    assert 0x497000 <= va < 0x498000, hex(va)
    return 0x95000 + (va - 0x497000)


def rel32(va_next, target):
    return struct.pack('<i', target - va_next)


def make_sbt(orig_bytes):
    n = struct.unpack_from('<H', orig_bytes, 0)[0]
    off = 2
    lines = []
    for i in range(n):
        ln = struct.unpack_from('<H', orig_bytes, off)[0]; off += 2
        raw = orig_bytes[off:off+ln]; off += ln
        lines.append(bytes(x ^ 0x30 for x in raw).decode('cp1251'))
    assert off == len(orig_bytes)
    assert any(s.startswith('options4=') for s in lines)
    new_lines = []
    for s in lines:
        new_lines.append(s)
        if s.startswith('options4='):
            new_lines += ['options5=Разрешение\n', 'options6=Масштабирование\n',
                          'options7=Выбор главы\n', 'options7v=Открыть\n',
                          'options8=Скорость мыши\n', 'options9=Масштаб курсора\n']
    out = bytearray(struct.pack('<H', len(new_lines)))
    for s in new_lines:
        raw = bytes(b ^ 0x30 for b in s.encode('cp1251'))
        out += struct.pack('<H', len(raw)) + raw
    return bytes(out)


def add_section(exe, name, va, raw, size, chars):
    e_lfanew = struct.unpack_from('<I', exe, 0x3c)[0]
    nsec = struct.unpack_from('<H', exe, e_lfanew + 6)[0]
    opt = e_lfanew + 24
    assert struct.unpack_from('<H', exe, e_lfanew + 20)[0] == 0xe0
    off = opt + 0xe0 + 40 * nsec
    assert off + 40 <= 0x1000
    rva = va - 0x400000
    struct.pack_into('<8sIIIIIIHHI', exe, off, name, size, rva, size, raw, 0, 0, 0, 0, chars)
    struct.pack_into('<H', exe, e_lfanew + 6, nsec + 1)
    soc = struct.unpack_from('<I', exe, opt + 4)[0]
    struct.pack_into('<I', exe, opt + 4, soc + size)
    soi = struct.unpack_from('<I', exe, opt + 56)[0]
    new_soi = (rva + size + 0xfff) & ~0xfff
    assert new_soi > soi
    struct.pack_into('<I', exe, opt + 56, new_soi)


def embed_icon():
    """Start from the original exe and replace its icon resources (all sizes from
    sb4.ico).  Done before the patch: UpdateResource grows .rsrc and moves the end
    of the image, and build_patch.SEC_VA/SEC_RAW expect that layout."""
    icon = GAME / 'sb4.ico'
    if not icon.is_file():
        raise SystemExit('missing ' + str(icon))
    import set_icon
    base = ORIG / 'sb4.exe'
    tmp = GAME / 'sb4.exe'
    tmp.write_bytes(base.read_bytes())
    set_icon.set_icon(str(tmp), str(icon))
    b = tmp.read_bytes()
    pe = struct.unpack_from('<I', b, 0x3c)[0]
    nsec = struct.unpack_from('<H', b, pe + 6)[0]
    max_rva = max_raw = 0
    for i in range(nsec):
        e = b[pe + 0x18 + 0xe0 + 40 * i:pe + 0x18 + 0xe0 + 40 * (i + 1)]
        vs, va, rs, ro = struct.unpack_from('<4I', e, 8)
        max_rva = max(max_rva, va + max(vs, rs))
        max_raw = max(max_raw, ro + rs)
    next_rva = (max_rva + 0xfff) & ~0xfff
    next_raw = (max_raw + 0xfff) & ~0xfff
    assert 0x400000 + next_rva == bp.SEC_VA and next_raw == bp.SEC_RAW, \
        (hex(next_rva), hex(next_raw), hex(bp.SEC_VA), hex(bp.SEC_RAW))
    return bytearray(b)


def main():
    exe = embed_icon()
    sbt_src = (ORIG / r'Elements\Text\interface.sbt').read_bytes()
    if len(exe) < bp.SEC_RAW + bp.SEC_LEN:
        exe += b'\x00' * (bp.SEC_RAW + bp.SEC_LEN - len(exe))

    a = bp.build()
    code = a.finish()
    L = a.labels

    def expect(va, bs):
        o = raw_text(va)
        got = bytes(exe[o:o+len(bs)])
        assert got == bs, (hex(va), got.hex(), bs.hex())

    def patch(va, data, fill=0x90):
        o = raw_text(va)
        exe[o:o+len(data)] = data
        for i in range(len(data), 5):
            exe[o+i] = fill

    def jmp_patch(va, target, n=5):
        expect(va, bytes(exe[raw_text(va):raw_text(va)+n]))
        o = raw_text(va)
        exe[o:o+5] = b'\xe9' + rel32(va + 5, target)
        for i in range(5, n):
            exe[o+i] = 0x90

    # --- sanity: original bytes at patch points
    expect(0x43822b, bytes.fromhex('6a006a006a'))
    expect(0x4333db, bytes.fromhex('0f8dec010000'))
    expect(0x432b36, bytes.fromhex('83f804'))
    expect(0x432b3f, bytes.fromhex('0fbf4df08b55e4'))
    expect(0x434e21, bytes.fromhex('83f804'))
    expect(0x434e2a, bytes.fromhex('0fbf4df08b55e8'))
    expect(0x435277, bytes.fromhex('0fbf450885c0'))
    expect(0x436380, bytes.fromhex('558bec81ec8c000000'))
    expect(0x436cdf, bytes.fromhex('890de04f4900'))
    expect(0x436d7f, bytes.fromhex('833dd8df480000'))
    expect(0x43701e, bytes.fromhex('c705304f490020030000c705344f490058020000'))
    assert all(x == 0x00 for x in exe[bp.SEC_RAW:bp.SEC_RAW + bp.SEC_LEN])

    # --- code into new section
    assert len(code) <= bp.CODE_LIMIT, (len(code), bp.CODE_LIMIT)
    exe[bp.SEC_RAW:bp.SEC_RAW + len(code)] = code
    add_section(exe, b'.hd\x00\x00\x00\x00\x00', bp.SEC_VA, bp.SEC_RAW, bp.SEC_LEN, bp.SEC_CHARS)

    # --- patches
    patch(0x43822b, b'\xe9' + rel32(0x43822b + 5, 0x438303))            # skip intro movies
    o = raw_text(0x4333db); exe[o:o+6] = b'\x0f\x8d' + rel32(0x4333db + 6, L['cave_init'])  # ctor exit
    o = raw_text(0x432b36); exe[o+2] = 9                                  # draw loop bound
    patch(0x432b3f, b'\xe9' + rel32(0x432b3f + 5, L['cave_draw']))        # draw row body
    o = raw_text(0x434e21); exe[o+2] = 9                                  # hit loop bound
    patch(0x434e2a, b'\xe9' + rel32(0x434e2a + 5, L['cave_hit']))         # hit row body
    patch(0x435277, b'\xe9' + rel32(0x435277 + 5, L['cave_action']))      # action prologue
    patch(0x436380, b'\xe9' + rel32(0x436380 + 5, L['wndhook']))          # WndProc mouse scaling
    patch(0x436cdf, b'\xe9' + rel32(0x436cdf + 5, L['start_hook']))       # window created: apply cfg
    patch(0x436d7f, b'\xe9' + rel32(0x436d7f + 5, L['frame_hook']))       # first frames: re-apply after dgVoodoo init
    # cursor clip: on activation the original WndProc helper 0x438380 does SetRect(2,2,798,598) +
    # ClipCursor (hardcoded 800x600), so at native resolution the cursor is stuck in the top-left
    # 800x600 until the game calls ClipCursor(NULL) a couple of seconds later. Return immediately.
    expect(0x438380, bytes.fromhex('558bec83ec10'))
    exe[raw_text(0x438380)] = 0xc3

    # --- native-resolution renderer: backbuffer = desktop, scale 2D vertices
    native = os.environ.get('HD_NO_NATIVE') != '1'
    scale2d = (os.environ.get('HD_FORCE_DRAW2D') == '1'
               or (native and os.environ.get('HD_NO_DRAW2D') != '1'))
    if native:
        o = raw_text(0x43701e)
        exe[o:o+5] = b'\xe8' + rel32(0x43701e + 5, L['d3d_prepare'])      # instead of writing 800x600
        exe[o+5:o+20] = b'\x90' * 15
    dp_sites = 0
    for off in range(0x1000, 0x86000 - 6):
        if (exe[off] == 0xff and 0x90 <= exe[off+1] <= 0x97
                and exe[off+2:off+6] == b'\x18\x01\x00\x00'):
            if scale2d:
                va = 0x400000 + off
                exe[off:off+5] = b'\xe8' + rel32(va + 5, L['draw2d'])
                exe[off+5] = 0x90
            dp_sites += 1
    assert dp_sites == 8, dp_sites
    dip_sites = 0
    for off in range(0x1000, 0x86000 - 6):
        if (exe[off] == 0xff and 0x90 <= exe[off+1] <= 0x97
                and exe[off+2:off+6] == b'\x1c\x01\x00\x00'):
            if scale2d:
                va = 0x400000 + off
                exe[off:off+5] = b'\xe8' + rel32(va + 5, L['draw2di'])
                exe[off+5] = 0x90
            dip_sites += 1
    assert dip_sites == 1, dip_sites
    # Bink preview video: CopyRects -> copy to texture + stretched quad
    if scale2d:
        # 3-byte call replaced by 5-byte call; clobbered "mov ecx,[ebp-0x1c]"
        # head is emulated at the end of video_copy, which jumps back to 0x4051dc
        expect(0x4051d6, bytes.fromhex('ff52708b4d'))
        o = raw_text(0x4051d6)
        exe[o:o+5] = b'\xe8' + rel32(0x4051d6 + 5, L['video_copy'])
        # fullscreen movie player CopyRects at 0x4253be (clobbers "test eax,eax")
        expect(0x4253be, bytes.fromhex('ff517085c0'))
        o = raw_text(0x4253be)
        exe[o:o+5] = b'\xe8' + rel32(0x4253be + 5, L['video_copy2'])

    # hi-res cursor sprites keep logical 48x48 size
    expect(0x4164a0, bytes.fromhex('8b4df464890d'))
    patch(0x4164a0, b'\xe9' + rel32(0x4164a0 + 5, L['cursor_fix']))

    # 2x menu cutouts: half logical size after load + 0.5-scaled tile builder
    expect(0x441455, bytes.fromhex('8b4d08518b55f88b028b4df8ff5064'))
    patch(0x441455, b'\xe9' + rel32(0x441455 + 5, L['cutout_load_hook']))
    o = raw_text(0x44145a); exe[o:o+10] = b'\x90' * 10   # old load call, returns to 0x441464
    expect(0x441cd9, bytes.fromhex('894d840fbf4510'))
    patch(0x441cd9, b'\xe9' + rel32(0x441cd9 + 5, L['cutout_tile_hook']))
    o = raw_text(0x441cde); exe[o:o+2] = b'\x90' * 2     # old movsx, original path resumes at 0x441ce0
    # 2x full-screen cutout (title01): single-texture loader instead of 256px tiling
    expect(0x440e74, bytes.fromhex('8d95f8feffff'))
    patch(0x440e74, b'\xe9' + rel32(0x440e74 + 5, L['tga_loader_hook']))
    o = raw_text(0x440e79); exe[o] = 0x90                  # last byte of old lea
    # first hook byte array (tl_orig) resumes at 0x440e7a

    # HD text/subtitle font atlases: 1024 -> 4096 (auto-clamped to MaxTextureWidth),
    # A4R4G4B4 -> A8R8G8B8, 8-bit alpha copy, advance formulas fixed for +0x6c
    # atlas 2048, supersample factor 4.0 in +0x6c
    # (kept only while the atlas is not clamped by the device)
    expect(0x40afd2, bytes.fromhex('c7426c0000803f'))
    exe[raw_text(0x40afd2) + 3:raw_text(0x40afd2) + 7] = struct.pack('<f', 4.0)
    expect(0x40afdf, bytes.fromhex('c7406800040000'))
    exe[raw_text(0x40afdf) + 3:raw_text(0x40afdf) + 7] = struct.pack('<I', 0x800)
    expect(0x40afec, bytes.fromhex('c7416400040000'))
    exe[raw_text(0x40afec) + 3:raw_text(0x40afec) + 7] = struct.pack('<I', 0x800)
    expect(0x40b091, bytes.fromhex('6a1a'))
    exe[raw_text(0x40b091) + 1] = 0x15                  # D3DFMT_A8R8G8B8
    expect(0x40b531, bytes.fromhex('8b8db0feffff'))
    patch(0x40b531, b'\xe9' + rel32(0x40b531 + 5, L['font_copy_px']))
    o = raw_text(0x40b531); exe[o + 5] = 0x90           # last byte of old mov
    # font texture sampler: POINT -> LINEAR (MINFILTER 0x11, MAGFILTER 0x10) so the
    # 4x supersampled glyphs are downscaled with antialiasing instead of dropping edge texels
    expect(0x40b906, bytes.fromhex('6a016a116a00'))
    exe[raw_text(0x40b906) + 1] = 0x02
    expect(0x40b921, bytes.fromhex('6a016a106a00'))
    exe[raw_text(0x40b921) + 1] = 0x02
    expect(0x40bb4b, bytes.fromhex('c745d800000000da4dd4'))
    patch(0x40bb4b, b'\xe9' + rel32(0x40bb4b + 5, L['font_adv_ml']))
    o = raw_text(0x40bb4b); exe[o + 5:o + 10] = b'\x90' * 5
    expect(0x40bc00, bytes.fromhex('c745d000000000da4dcc'))
    patch(0x40bc00, b'\xe9' + rel32(0x40bc00 + 5, L['font_adv_mg']))
    o = raw_text(0x40bc00); exe[o + 5:o + 10] = b'\x90' * 5
    expect(0x40bdac, bytes.fromhex('8b4868898d18feffffc7851cfeffff00000000da8d18feffff'))
    patch(0x40bdac, b'\xe9' + rel32(0x40bdac + 5, L['font_adv_dl']))
    o = raw_text(0x40bdac); exe[o + 5:o + 19] = b'\x90' * 14

    # --- data in .data1 raw padding
    base = 0x497900
    exe[raw_data1(base):raw_data1(base) + 0x500] = b'\x00' * 0x500

    def raw_data(va):
        if 0x497000 <= va < 0x498000:
            return 0x95000 + (va - 0x497000)
        assert bp.HD_DATA <= va < bp.SEC_VA + bp.SEC_LEN, hex(va)
        return bp.SEC_RAW + (va - bp.SEC_VA)

    def putstr(va, s):
        b = s.encode('cp1251') + b'\x00'
        oo = raw_data(va); exe[oo:oo+len(b)] = b

    def put32(va, v):
        struct.pack_into('<I', exe, raw_data(va), v)

    put32(bp.SET_LF, 0)
    put32(bp.LF_K, 0x3F3851EC)   # 0.72f lighting scale factor
    for _loops, _pref in ((bp.LF_SL_SITES, 'lf_sl'), (bp.LF_RS_SITES, 'lf_rs')):
        for _i, (_va, _reg) in enumerate(_loops):
            patch(_va, b'\xe8' + rel32(_va + 5, L['%s_%d' % (_pref, _i)]) + b'\x90')
    putstr(bp.TEX_HEX, '0123456789abcdef')
    putstr(bp.TEX_SUB, 'HD\\tex3d\\')
    patch(bp.TEX_CREATE_VA, b'\xe9' + rel32(bp.TEX_CREATE_VA + 5, L['tex_hd']) + b'\x90')
    putstr(bp.S_OPT5, 'options5')
    putstr(bp.S_OPT6, 'options6')
    putstr(bp.S_OPT7, 'options7')
    putstr(bp.S_OPT7V, 'options7v')
    putstr(bp.S_OPT8, 'options8')
    putstr(bp.S_OPT9, 'options9')
    putstr(bp.S_TITLE02, 'Title02')
    for i, n in enumerate(bp.MODE_NAMES):
        putstr(bp.MODE_STR + i * 32, n)
        put32(bp.MODE_TBL + i * 4, bp.MODE_STR + i * 32)
    putstr(bp.S_USER32, 'user32.dll')
    putstr(bp.CFGNAME, 'sb4hd.cfg')
    putstr(bp.S_SWL, 'SetWindowLongA')
    putstr(bp.S_AWRE, 'AdjustWindowRectEx')
    putstr(bp.S_EDS, 'EnumDisplaySettingsA')
    put32(bp.EDS_PTR, 0)
    put32(bp.ENUM_DONE, 0)
    put32(bp.MODE_CNT, 0)
    put32(bp.CUR_RES, 0)
    put32(bp.CUR_MODE, bp.DEFAULT_MODE)
    put32(bp.LIST_OPEN, 0)
    put32(bp.LIST_TOP, 0)
    put32(bp.LIST_HOVER, 0)
    put32(bp.SWALLOW, 0)
    put32(bp.F800, 0x44480000)   # 800.0f
    put32(bp.F600, 0x44160000)   # 600.0f
    put32(bp.SET_MS, 100)
    put32(bp.SET_CS, 100)
    put32(bp.DRAG, 0)
    put32(bp.CURMGR, 0)
    put32(bp.MS_OK, 0)
    put32(bp.F256, 0x43800000)   # 256.0f
    put32(bp.F192, 0x43400000)   # 192.0f
    put32(bp.F128, 0x43000000)   # 128.0f
    put32(bp.VTEX, 0)
    put32(bp.VW, 0)
    put32(bp.VH, 0)
    put32(bp.VRET, 0)

    sbt = make_sbt(sbt_src)
    (GAME / 'sb4.exe').write_bytes(exe)
    (GAME / r'Elements\Text\interface.sbt').write_bytes(sbt)
    print('patched sb4.exe:', len(exe), 'bytes; code', len(code))
    print('patched interface.sbt:', len(sbt), 'bytes (was', len(sbt_src), ')')
    print('draw2d call sites patched:', dp_sites, 'indexed:', dip_sites)
    for k in L:
        if k in ('wndhook', 'd3d_prepare', 'draw2d', 'cave_init', 'cave_draw', 'cave_hit',
                 'cave_action', 'apply_window', 'start_hook', 'load_cfg', 'write_cfg',
                 'slider_set_x', 'slider_drag', 'apply_cursor_scale'):
            print(f'  {k:14s} {L[k]:#x}')


if __name__ == '__main__':
    main()
