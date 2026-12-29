# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 durdome <https://github.com/durdome>
import os, pathlib, struct, sys, shutil
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32

# Toolkit лежит в <игра>\HD: папка игры — родитель toolkit, бэкап — соседняя ..._ORIGINAL.
TOOLKIT = pathlib.Path(__file__).resolve().parent.parent
GAME = TOOLKIT.parent
ORIG = GAME.with_name(GAME.name + "_ORIGINAL")

TEXT_VA = 0x401000
TEXT_RAW = 0x1000

# new executable section .hd (RWX): patched code in [SEC_VA, HD_DATA),
# runtime data (display mode list, list-overlay state, quad scratch, settings) at HD_DATA.
# Layout: apply_patch first embeds the HD icon into the original exe (UpdateResource
# grows .rsrc to RVA 0x98000..0xd6000 / raw 0x96000..0xd4000); .hd is appended
# right after it: VA 0x4d6000 (RVA 0xd6000), raw 0xd4000.
SEC_VA = 0x4d6000
SEC_RAW = 0xd4000
SEC_LEN = 0x7800
SEC_CHARS = 0xE0000020

# custom data in .data1 raw padding (file-backed, writable, VA 0x497900..0x497fff)
D_LABEL   = 0x497900   # 0x40  "Выбор главы" (via 0x418840 from options7)
D_ACTION  = 0x497940   # 0x40  "Открыть" (options7v)
D_LEXT    = 0x497980   # 8     extents of D_LABEL (w,h)
D_AEXT    = 0x497988   # 8     extents of D_ACTION
D_L5EXT   = 0x497990   # 8     extents of D_L6 (label row 4)
D_L6EXT   = 0x497998   # 8     extents of D_L7 (label row 5)
S_OPT5    = 0x4979a0   # "options5" -> "Разрешение"
S_OPT7V   = 0x4979b0   # "options7v" -> "Открыть"
S_TITLE02 = 0x4979c0
S_OPT6    = 0x4979d0   # "options6" -> "Режим окна"
S_OPT7    = 0x4979e0   # "options7" -> "Выбор главы"
D_L6      = 0x497a10   # 0x40  "Разрешение" (options5)
D_L7      = 0x497a50   # 0x40  "Масштабирование" (options6)
CUR_RES   = 0x497b50   # dword: index in runtime display mode list
CUR_MODE  = 0x497b54   # dword (0 = borderless fullscreen, 1 = windowed)
SWL_PTR   = 0x497b58   # dword SetWindowLongA
AWRE_PTR  = 0x497b5c   # dword AdjustWindowRectEx
WRBUF     = 0x497b60   # 8 bytes (old cfg buffer, unused)
PENDING   = 0x497b68   # dword: frames left to re-apply window geometry (dgVoodoo resets style at init)
S_USER32  = 0x497b70   # 16
CFGNAME   = 0x497b80   # 16
CFG_PATH  = 0x497c20   # 260
S_SWL     = 0x497d30   # 16
S_AWRE    = 0x497d40   # 24
# native-resolution renderer: backbuffer = desktop size, 2D XYZRHW vertices scaled
TARGET_W  = 0x497d60   # dword
TARGET_H  = 0x497d64   # dword
SX        = 0x497d68   # float  TARGET_W / 800
SY        = 0x497d6c   # float  TARGET_H / 600
ISX       = 0x497d70   # float  800 / TARGET_W
ISY       = 0x497d74   # float  600 / TARGET_H
F800      = 0x497d78   # float  800.0
F600      = 0x497d7c   # float  600.0
VTEX      = 0x497d80   # dword  IDirect3DTexture8* for Bink video frame
VW        = 0x497d84   # dword  video width
VH        = 0x497d88   # dword  video height
VERT      = 0x497da0   # 4 * 24 bytes XYZRHW|TEX1 quad vertices
VSAVE_R   = 0x497e00   # 11 dwords saved render states
VSAVE_T   = 0x497e30   # 13 dwords saved texture stage states
VRET      = 0x497e94   # dword  video_copy return-site selector
S_OPT8    = 0x497aa0   # "options8" -> "Скорость мыши"
S_OPT9    = 0x497ab0   # "options9" -> "Масштаб курсора"
S_EDS     = 0x497e98   # "EnumDisplaySettingsA" (24)
D3D8_CREATE8 = 0x486220
DEV_PTR   = 0x494ff8   # IDirect3DDevice8* (global)

# runtime data inside .hd section (writable)
MAX_MODES = 64
HD_DATA   = SEC_VA + 0x4800
CODE_LIMIT = HD_DATA - SEC_VA
MODE_CNT  = HD_DATA + 0x000   # dword number of available display modes
MODE_W    = HD_DATA + 0x004   # 64 dwords
MODE_H    = HD_DATA + 0x104   # 64 dwords
MEXT      = HD_DATA + 0x204   # 64 * 8 extents (w,h) of "WxH" strings
TMPSTR    = HD_DATA + 0x404   # 32 bytes
EDS_PTR   = HD_DATA + 0x424   # dword EnumDisplaySettingsA
ENUM_DONE = HD_DATA + 0x428   # dword
CFG_BUF   = HD_DATA + 0x42c   # 32 bytes cfg read/write buffer
LIST_OPEN = HD_DATA + 0x44c   # dword resolution list overlay visible
LIST_TOP  = HD_DATA + 0x450   # dword first visible row
LIST_HOVER= HD_DATA + 0x454   # dword highlighted row
SWALLOW   = HD_DATA + 0x458   # dword vk whose keyup must be swallowed
ENUM_BUF  = HD_DATA + 0x460   # DEVMODEA (156 bytes)
MODE_STR  = HD_DATA + 0x500   # 2 * 32 bytes
MODE_TBL  = HD_DATA + 0x540   # 2 dwords
MODE_EXT  = HD_DATA + 0x548   # 2 * 8 extents
QSAVE_R   = HD_DATA + 0x560   # 16 dwords saved render states
QSAVE_T   = HD_DATA + 0x5a0   # 8 dwords saved texture stage states
QV        = HD_DATA + 0x5c0   # 6 * 20 bytes XYZRHW|DIFFUSE quad
QSAVE_VS  = HD_DATA + 0x638   # dword
QSAVE_TMP = HD_DATA + 0x640   # 8 bytes float scratch

# --- 2.5: sliders (mouse speed, cursor scale) ---
SET_BASE  = HD_DATA + 0x648   # 2 dwords: mouse speed % (20..200), cursor scale % (50..200)
SET_MS    = SET_BASE + 0
SET_CS    = SET_BASE + 4
SET_LF    = SET_BASE + 8   # dword: lighting-overexposure fix (0 = off/original, 1 = on)
DRAG      = HD_DATA + 0x654   # dword: active slider row+1 while mouse is held (0 = none)
SM_EXT    = HD_DATA + 0x658   # 2 * 8 extents of slider labels
VAL_TMP   = HD_DATA + 0x670   # 16 bytes value string ("100%")
VAL_EXT   = HD_DATA + 0x680   # 8 bytes extent of value string
CURMGR    = HD_DATA + 0x688   # dword cursor manager (set at cursor load)
MS_OK     = HD_DATA + 0x68c   # dword mouse-speed state initialized
MS_PREVX  = HD_DATA + 0x690
MS_CURX   = HD_DATA + 0x694
MS_PREVY  = HD_DATA + 0x698
MS_CURY   = HD_DATA + 0x69c
MS_RAWX   = HD_DATA + 0x6a0
MS_RAWY   = HD_DATA + 0x6a4
DTMP      = HD_DATA + 0x6a8   # 6 dwords draw scratch
D_L8      = HD_DATA + 0x6c0   # 0x40 label "Скорость мыши"
D_L9      = HD_DATA + 0x700   # 0x40 label "Масштаб курсора"
F256      = HD_DATA + 0x780   # float 256.0
F192      = HD_DATA + 0x784   # float 192.0 (cursor texture is 192x192)
F128      = HD_DATA + 0x788   # float 128.0 (logical size of a 256px tile at 0.5 scale)

# HD menu cutouts: basenames (djb2, lowercase, last 16 chars of the path incl. ".tga")
# converted from 2x upscaled PNGs; after load their logical size is halved and
# scale is set to 0.5, textures stay 2x.
CUTOUT_TITLE01_HASH = 0xe280d648   # full-screen 2x cutout: single big texture
# HD cursor sprites (1024x1024 TGA): single texture via the same loader path
# (16 tiles match the 16-tile limit, but the multi-tile draw ignores the sprite
# scale; single texture keeps the stock scaled draw). Basenames djb2:
CURSOR_HASHES = [
    0x19d24444,  # cursor01
    0x19d24445,  # cursor02
]
# 2x full-screen chapter loading screens (1600x1200 JPEG rewritten as .sbg):
# basenames (djb2): Chapter01..Chapter08, Chapter02b, Chapter03b
LOADING_BG_HASHES = [
    0x3179ed0d,  # chapter01
    0x3179ed0e,  # chapter02
    0x60b78f30,  # chapter02b
    0x3179ed0f,  # chapter03
    0x60b78f51,  # chapter03b
    0x3179ed10,  # chapter04
    0x3179ed11,  # chapter05
    0x3179ed12,  # chapter06
    0x3179ed13,  # chapter07
    0x3179ed14,  # chapter08
]
CUTOUT_2X_HASHES = [
    0x7c9deb76,  # sign
    0x42aefb8a,  # continue
    0x0b87054b,  # newover
    0x718e4981,  # loadover
    0x9c17128d,  # optionsover
    0xb1b49206,  # continueover
    0xf07fab84,  # quitover
    0x7513c2fd,  # sliderbar
    0x1bfde628,  # slider
    0xaffa62e2,  # options1
    0xaffa62e3,  # options2
]

# slider table (rows 6..7 -> k = 0..1)
SL_N      = 2
SL_MIN    = (20, 50)
SL_MAX    = (200, 200)
SL_STEP   = (10, 10)
SL_CNT    = (18, 15)          # (max-min)/step = number of intervals
# native slider cutouts (see game's options draw): rope centered at x=600, knob
# travel = 240 logical px starting at rope.x + 32
SL_ROPE_CX = 600
SL_ROPE_W = 327               # sliderbar.tga width (logical px)
SL_KNOB_X0 = 32
SL_KNOB_TRAVEL = 240
SL_TRACK0 = SL_ROPE_CX - SL_ROPE_W // 2 + SL_KNOB_X0   # 469: knob x at min
SL_VALX = 425                 # right edge of the value text (left of the rope)

# curated list: most common 4:3 / 5:4 / 16:10 / 16:9 resolutions, 800x600 .. 2560x1440
RES_MODES = [(800, 600), (1024, 768), (1280, 720), (1280, 1024), (1366, 768),
             (1440, 900), (1600, 900), (1680, 1050), (1920, 1080), (1920, 1200), (2560, 1440)]
MODE_NAMES = ["Безрамочный на весь экран", "Оконный"]
DEFAULT_RES = (800, 600)
DEFAULT_MODE = 1

# resolution list overlay geometry (logical 800x600)
NVIS = 8
ITEMH = 30
PX0, PY0, PX1, PY1 = 310, 150, 740, 406
PAD = 8
LX0, LX1 = PX0 + 8, PX1 - 24
IY0, IY1 = PY0 + PAD, PY0 + PAD + NVIS * ITEMH
SCX0, SCX1 = PX1 - 20, PX1 - 12
SCY0, SCY1 = IY0, IY1

ROW_BASE = 88    # y of first row (text top)
ROW_STEP = 46    # advance between rows
# The native options2 rope frame around the selected value is a 128x128 logical
# quad (text row + ~100 px of frame), i.e. taller than the 46 px row pitch, so
# the frames of rows 2 (subtitles) and 3 (graphics quality) overlapped.  Extra
# vertical gaps: before row 3 (frame2 must clear frame3) and before row 4
# (frame3 must clear the "resolution" label).
ROW_GAP3 = 28    # extra y before row 3 (after row 2)
ROW_GAP4 = 8     # additional extra y for row 4 and everything below

def row_y(i):
    y = ROW_BASE + i * ROW_STEP
    if i >= 3:
        y += ROW_GAP3
    if i >= 4:
        y += ROW_GAP4
    return y


ROW_RES = 4      # rows 0..3 are native; custom rows follow
ROW_MODE = 5
ROW_SLIDER0 = 6  # rows 6,7: mouse speed, cursor scale
ROW_CHAPTER = 8  # chapter select is last


class Asm:
    def __init__(self, base):
        self.base = base
        self.b = bytearray()
        self.labels = {}
        self.fix = []
    def pc(self):
        return self.base + len(self.b)
    def label(self, name):
        assert name not in self.labels, name
        self.labels[name] = self.pc()
    def emit(self, *bs):
        for x in bs:
            if isinstance(x, (bytes, bytearray)):
                self.b += x
            else:
                self.b.append(x & 0xff)
    def imm32(self, v):
        self.b += struct.pack('<I', v & 0xffffffff)
    def rel32(self, target, at_end):
        self.fix.append(('rel32', at_end, target))
    # instructions
    def push(self, v):
        if -128 <= v <= 127:
            self.emit(0x6a, v)
        else:
            self.emit(0x68); self.imm32(v)
    def push_label(self, name):
        self.emit(0x68); self.b += b'\0\0\0\0'; self.fix.append(('abs32', len(self.b) - 4, name))
    def mov_ecx_mem(self, addr):
        self.emit(0x8b, 0x0d); self.imm32(addr)
    def mov_eax_mem(self, addr):
        self.emit(0xa1); self.imm32(addr)
    def mov_mem_eax(self, addr):
        self.emit(0xa3); self.imm32(addr)
    def mov_edx_mem(self, addr):
        self.emit(0x8b, 0x15); self.imm32(addr)
    def mov_ebx_mem(self, addr):
        self.emit(0x8b, 0x1d); self.imm32(addr)
    def mov_esi_mem(self, addr):
        self.emit(0x8b, 0x35); self.imm32(addr)
    def mov_edi_mem(self, addr):
        self.emit(0x8b, 0x3d); self.imm32(addr)
    def mov_mem_ecx(self, addr):
        self.emit(0x89, 0x0d); self.imm32(addr)
    def mov_mem_edx(self, addr):
        self.emit(0x89, 0x15); self.imm32(addr)
    def mov_mem_ebx(self, addr):
        self.emit(0x89, 0x1d); self.imm32(addr)
    def mov_mem_esi(self, addr):
        self.emit(0x89, 0x35); self.imm32(addr)
    def mov_mem_edi(self, addr):
        self.emit(0x89, 0x3d); self.imm32(addr)
    def mov_mem_imm32(self, addr, v):
        self.emit(0xc7, 0x05); self.imm32(addr); self.imm32(v)
    def mov_eax_imm(self, v):
        self.emit(0xb8); self.imm32(v)
    def mov_ecx_imm(self, v):
        self.emit(0xb9); self.imm32(v)
    def mov_edx_imm(self, v):
        self.emit(0xba); self.imm32(v)
    def mov_esi_imm(self, v):
        self.emit(0xbe); self.imm32(v)
    def mov_edi_imm(self, v):
        self.emit(0xbf); self.imm32(v)
    def call_mem(self, addr):
        self.emit(0xff, 0x15); self.imm32(addr)
    def call(self, target):
        self.emit(0xe8); self.b += b'\0\0\0\0'; self.rel32(target, len(self.b))
    def jmp(self, target):
        self.emit(0xe9); self.b += b'\0\0\0\0'; self.rel32(target, len(self.b))
    def jcc(self, cc, target):
        self.emit(0x0f, cc); self.b += b'\0\0\0\0'; self.rel32(target, len(self.b))
    def jcc8(self, op, target):
        self.emit(op, 0); self.fix.append(('rel8', len(self.b), target))
    def je(self, t): self.jcc(0x84, t)
    def jne(self, t): self.jcc(0x85, t)
    def jl(self, t): self.jcc(0x8c, t)
    def jge(self, t): self.jcc(0x8d, t)
    def jb(self, t): self.jcc(0x82, t)
    def jle(self, t): self.jcc(0x8e, t)
    def jg(self, t): self.jcc(0x8f, t)
    def js(self, t): self.jcc(0x88, t)
    def jns(self, t): self.jcc(0x89, t)
    def ja(self, t): self.jcc(0x87, t)
    def jae(self, t): self.jcc(0x83, t)
    def jbe(self, t): self.jcc(0x86, t)
    def je_s(self, t): self.jcc8(0x74, t)
    def jne_s(self, t): self.jcc8(0x75, t)
    def finish(self):
        out = bytearray(self.b)
        for kind, off, target in self.fix:
            tv = self.labels[target] if isinstance(target, str) else target
            if kind == 'rel32':
                val = (tv - (self.base + off)) & 0xffffffff
                out[off-4:off] = struct.pack('<I', val)
            elif kind == 'rel8':
                val = tv - (self.base + off)
                assert -128 <= val <= 127, (val, target, hex(self.base + off))
                out[off-1] = val & 0xff
            elif kind == 'abs32':
                out[off:off+4] = struct.pack('<I', tv & 0xffffffff)
        return bytes(out)


# ---------------------------------------------------------------- int formatting
def build_format(a):
    # putint: eax=value, edi=dest -> decimal digits, edi advanced (preserves ebx,ecx,edx)
    a.label('putint')
    a.emit(0x53, 0x51, 0x52)                # push ebx, ecx, edx
    a.emit(0xbb); a.imm32(10)               # mov ebx, 10
    a.emit(0x31, 0xc9)                      # xor ecx, ecx
    a.emit(0x85, 0xc0)                      # test eax, eax
    a.jne('pui_loop')
    a.emit(0xc6, 0x07, 0x30)                # mov byte [edi], '0'
    a.emit(0x47)                            # inc edi
    a.jmp('pui_end')
    a.label('pui_loop')
    a.emit(0x31, 0xd2)                      # xor edx, edx
    a.emit(0xf7, 0xf3)                      # div ebx
    a.emit(0x80, 0xc2, 0x30)                # add dl, '0'
    a.emit(0x52)                            # push edx
    a.emit(0x41)                            # inc ecx
    a.emit(0x85, 0xc0)                      # test eax, eax
    a.jne('pui_loop')
    a.label('pui_pop')
    a.emit(0x5a)                            # pop edx
    a.emit(0x88, 0x17)                      # mov [edi], dl
    a.emit(0x47)                            # inc edi
    a.emit(0x49)                            # dec ecx
    a.jne('pui_pop')
    a.label('pui_end')
    a.emit(0x5a, 0x59, 0x5b)                # pop edx, ecx, ebx
    a.emit(0xc3)
    # format_res: eax=index -> TMPSTR="WxH"; returns eax=index; preserves ebx,esi,edi,ebp
    a.label('format_res')
    a.emit(0x50)                            # push eax (index)
    a.emit(0x53, 0x51, 0x52, 0x57)          # push ebx, ecx, edx, edi
    a.emit(0x8b, 0x0c, 0x85); a.imm32(MODE_H)   # mov ecx,[eax*4+MODE_H]
    a.emit(0x8b, 0x04, 0x85); a.imm32(MODE_W)   # mov eax,[eax*4+MODE_W]
    a.emit(0x51)                            # push ecx (H)
    a.mov_edi_imm(TMPSTR)
    a.call('putint')
    a.emit(0xc6, 0x07, ord('x'))            # mov byte [edi],'x'
    a.emit(0x47)                            # inc edi
    a.emit(0x58)                            # pop eax (H)
    a.call('putint')
    a.emit(0xc6, 0x07, 0)                   # mov byte [edi],0
    a.emit(0x5f, 0x5a, 0x59, 0x5b)          # pop edi, edx, ecx, ebx
    a.emit(0x58)                            # pop eax (index)
    a.emit(0xc3)


# ---------------------------------------------------------------- display mode list
def build_modes(a):
    # sort_modes: insertion sort of MODE_W/MODE_H/MEXT by (W,H)
    a.label('sort_modes')
    a.emit(0x60)                            # pushad
    a.emit(0xbb); a.imm32(1)                # mov ebx, 1
    a.label('sm_i')
    a.emit(0x3b, 0x1d); a.imm32(MODE_CNT)   # cmp ebx,[MODE_CNT]
    a.jae('sm_done')
    a.emit(0x8b, 0x04, 0x9d); a.imm32(MODE_W)        # mov eax,[ebx*4+MODE_W] keyW
    a.emit(0x8b, 0x0c, 0x9d); a.imm32(MODE_H)        # mov ecx,[ebx*4+MODE_H] keyH
    a.emit(0x8b, 0x14, 0xdd); a.imm32(MEXT)          # mov edx,[ebx*8+MEXT]
    a.emit(0x8b, 0x34, 0xdd); a.imm32(MEXT + 4)      # mov esi,[ebx*8+MEXT+4]
    a.emit(0x89, 0xdf)                      # mov edi, ebx (j)
    a.label('sm_j')
    a.emit(0x85, 0xff)                      # test edi, edi
    a.je('sm_place')
    a.emit(0x39, 0x04, 0xbd); a.imm32(MODE_W - 4)    # cmp [edi*4-4+MODE_W], eax
    a.ja('sm_shift')
    a.jb('sm_place')
    a.emit(0x39, 0x0c, 0xbd); a.imm32(MODE_H - 4)    # cmp [edi*4-4+MODE_H], ecx
    a.jbe('sm_place')
    a.label('sm_shift')
    a.emit(0x50)                            # push eax
    a.emit(0x8b, 0x04, 0xbd); a.imm32(MODE_W - 4)
    a.emit(0x89, 0x04, 0xbd); a.imm32(MODE_W)
    a.emit(0x8b, 0x04, 0xbd); a.imm32(MODE_H - 4)
    a.emit(0x89, 0x04, 0xbd); a.imm32(MODE_H)
    a.emit(0x8b, 0x04, 0xbd); a.imm32(MEXT - 8)
    a.emit(0x89, 0x04, 0xbd); a.imm32(MEXT)
    a.emit(0x8b, 0x04, 0xbd); a.imm32(MEXT - 4)
    a.emit(0x89, 0x04, 0xbd); a.imm32(MEXT + 4)
    a.emit(0x58)                            # pop eax
    a.emit(0x4f)                            # dec edi
    a.jmp('sm_j')
    a.label('sm_place')
    a.emit(0x89, 0x04, 0xbd); a.imm32(MODE_W)
    a.emit(0x89, 0x0c, 0xbd); a.imm32(MODE_H)
    a.emit(0x89, 0x14, 0xbd); a.imm32(MEXT)
    a.emit(0x89, 0x34, 0xbd); a.imm32(MEXT + 4)
    a.emit(0x43)                            # inc ebx
    a.jmp('sm_i')
    a.label('sm_done')
    a.emit(0x61, 0xc3)                      # popad; ret

    # find_or_add(W,H): returns index; adds + sorts if missing (stdcall, 2 args)
    a.label('find_or_add')
    a.emit(0x60)                            # pushad
    a.emit(0x8b, 0x44, 0x24, 36)            # mov eax,[esp+36] W
    a.emit(0x8b, 0x4c, 0x24, 40)            # mov ecx,[esp+40] H
    a.emit(0x31, 0xf6)                      # xor esi, esi
    a.label('fa_search')
    a.emit(0x3b, 0x35); a.imm32(MODE_CNT)   # cmp esi,[MODE_CNT]
    a.jae('fa_add')
    a.emit(0x39, 0x04, 0xb5); a.imm32(MODE_W)   # cmp [esi*4+MODE_W], eax
    a.jne('fa_next')
    a.emit(0x39, 0x0c, 0xb5); a.imm32(MODE_H)   # cmp [esi*4+MODE_H], ecx
    a.je('fa_found')
    a.label('fa_next')
    a.emit(0x46)                            # inc esi
    a.jmp('fa_search')
    a.label('fa_found')
    a.emit(0x89, 0x74, 0x24, 28)            # mov [esp+28], esi (saved eax)
    a.emit(0x61)                            # popad
    a.emit(0xc2, 8, 0)                      # ret 8
    a.label('fa_add')
    a.mov_edx_mem(MODE_CNT)
    a.emit(0x83, 0xfa, MAX_MODES)           # cmp edx, MAX_MODES
    a.jae('fa_full')
    a.emit(0x89, 0x04, 0x95); a.imm32(MODE_W)   # mov [edx*4+MODE_W], eax
    a.emit(0x89, 0x0c, 0x95); a.imm32(MODE_H)   # mov [edx*4+MODE_H], ecx
    a.emit(0xc7, 0x04, 0xd5); a.imm32(MEXT); a.imm32(0)
    a.emit(0xc7, 0x04, 0xd5); a.imm32(MEXT + 4); a.imm32(0)
    a.emit(0x42)                            # inc edx
    a.emit(0x89, 0x15); a.imm32(MODE_CNT)   # mov [MODE_CNT], edx
    a.call('sort_modes')
    a.emit(0x8b, 0x44, 0x24, 36)            # eax = W
    a.emit(0x8b, 0x4c, 0x24, 40)            # ecx = H
    a.emit(0x31, 0xf6)                      # xor esi, esi
    a.label('fa_find2')
    a.emit(0x39, 0x04, 0xb5); a.imm32(MODE_W)
    a.jne('fa_f2n')
    a.emit(0x39, 0x0c, 0xb5); a.imm32(MODE_H)
    a.je('fa_found')
    a.label('fa_f2n')
    a.emit(0x46)
    a.jmp('fa_find2')
    a.label('fa_full')
    a.emit(0xc7, 0x44, 0x24, 28); a.imm32(0)   # mov dword [esp+28], 0
    a.emit(0x61)                            # popad
    a.emit(0xc2, 8, 0)                      # ret 8

    # enum_modes: fill the list with the curated resolution table (sorted by W,H)
    a.label('enum_modes')
    a.emit(0x60)                            # pushad
    a.emit(0x83, 0x3d); a.imm32(ENUM_DONE); a.emit(0)
    a.jne('em_ret')
    a.mov_mem_imm32(MODE_CNT, 0)
    for w, h in RES_MODES:
        a.push(h); a.push(w); a.call('find_or_add')
    a.mov_mem_imm32(ENUM_DONE, 1)
    a.label('em_ret')
    a.emit(0x61, 0xc3)                      # popad; ret


# ---------------------------------------------------------------- resolution list overlay input
def build_wndlist(a):
    # fix_top: keep LIST_HOVER inside the visible window [LIST_TOP, LIST_TOP+NVIS)
    a.label('fix_top')
    a.emit(0x50, 0x51, 0x52)                # push eax, ecx, edx
    a.mov_eax_mem(LIST_HOVER)
    a.mov_ecx_mem(LIST_TOP)
    a.emit(0x39, 0xc8)                      # cmp eax, ecx
    a.jae('ft_below')
    a.emit(0x89, 0xc1)                      # mov ecx, eax
    a.jmp('ft_set')
    a.label('ft_below')
    a.emit(0x8d, 0x51, NVIS)                # lea edx,[ecx+NVIS]
    a.emit(0x39, 0xd0)                      # cmp eax, edx
    a.jb('ft_set')
    a.emit(0x8d, 0x48, (256 - NVIS + 1) & 0xff)   # lea ecx,[eax-NVIS+1]
    a.label('ft_set')
    a.emit(0x85, 0xc9)                      # test ecx, ecx
    a.jns('ft_nn')
    a.emit(0x31, 0xc9)                      # xor ecx, ecx
    a.label('ft_nn')
    a.mov_edx_mem(MODE_CNT)
    a.emit(0x83, 0xea, NVIS)                # sub edx, NVIS
    a.jns('ft_maxok')
    a.emit(0x31, 0xd2)                      # xor edx, edx
    a.label('ft_maxok')
    a.emit(0x39, 0xd1)                      # cmp ecx, edx
    a.jle('ft_ok')
    a.emit(0x89, 0xd1)                      # mov ecx, edx
    a.label('ft_ok')
    a.mov_mem_ecx(LIST_TOP)
    a.emit(0x5a, 0x59, 0x58)                # pop edx, ecx, eax
    a.emit(0xc3)

    # apply_sel: eax=index -> CUR_RES, save cfg, apply window, close list
    a.label('apply_sel')
    a.emit(0x60)                            # pushad
    a.mov_mem_eax(CUR_RES)
    a.mov_mem_imm32(LIST_OPEN, 0)
    a.call('write_cfg')
    a.call('apply_window')
    a.emit(0x61, 0xc3)                      # popad; ret

    # wnd_list(msg, wParam, lParam) -> eax=1 if message consumed (stdcall, 3 args)
    a.label('wnd_list')
    a.emit(0x55, 0x8b, 0xec)                # push ebp; mov ebp, esp
    a.emit(0x53, 0x56, 0x57)                # push ebx, esi, edi
    a.emit(0x8b, 0x45, 0x08)                # eax = msg
    a.emit(0x8b, 0x4d, 0x0c)                # ecx = wParam
    a.emit(0x8b, 0x55, 0x10)                # edx = lParam
    a.emit(0x3d); a.imm32(0x101)            # cmp eax, WM_KEYUP
    a.jne('wl_not_ku')
    a.emit(0x3b, 0x0d); a.imm32(SWALLOW)    # cmp ecx,[SWALLOW]
    a.jne('wl_ku2')
    a.mov_mem_imm32(SWALLOW, 0)
    a.jmp('wl_yes')
    a.label('wl_ku2')
    a.emit(0x83, 0x3d); a.imm32(LIST_OPEN); a.emit(0)
    a.je('wl_no')
    a.emit(0x80, 0xf9, 0x26); a.je('wl_yes')
    a.emit(0x80, 0xf9, 0x28); a.je('wl_yes')
    a.emit(0x80, 0xf9, 0x21); a.je('wl_yes')
    a.emit(0x80, 0xf9, 0x22); a.je('wl_yes')
    a.emit(0x80, 0xf9, 0x24); a.je('wl_yes')
    a.emit(0x80, 0xf9, 0x23); a.je('wl_yes')
    a.emit(0x80, 0xf9, 0x0d); a.je('wl_yes')
    a.emit(0x80, 0xf9, 0x1b); a.je('wl_yes')
    a.jmp('wl_no')
    a.label('wl_not_ku')
    a.emit(0x83, 0x3d); a.imm32(LIST_OPEN); a.emit(0)
    a.je('wl_no')
    a.emit(0x3d); a.imm32(0x200)            # WM_MOUSEMOVE
    a.je('wl_move')
    a.emit(0x3d); a.imm32(0x201)            # WM_LBUTTONDOWN
    a.je('wl_move')
    a.emit(0x3d); a.imm32(0x20a)            # WM_MOUSEWHEEL
    a.je('wl_wheel')
    a.emit(0x3d); a.imm32(0x100)            # WM_KEYDOWN
    a.je('wl_keydown')
    a.emit(0x3d); a.imm32(0x202)
    a.jb('wl_no')
    a.emit(0x3d); a.imm32(0x20c)
    a.jbe('wl_yes')
    a.jmp('wl_no')
    # ---- mouse move / left button: logical coords already in lParam
    a.label('wl_move')
    a.emit(0x0f, 0xb7, 0xf2)                # movzx esi, dx (x)
    a.emit(0x89, 0xd7)                      # mov edi, edx
    a.emit(0xc1, 0xef, 16)                  # shr edi, 16
    a.emit(0x81, 0xe7, 0xff, 0xff, 0, 0)    # and edi, 0xffff (y)
    a.emit(0x81, 0xfe); a.imm32(LX0)
    a.jb('wl_outside')
    a.emit(0x81, 0xfe); a.imm32(LX1)
    a.jae('wl_outside')
    a.emit(0x81, 0xff); a.imm32(IY0)
    a.jb('wl_outside')
    a.emit(0x81, 0xff); a.imm32(IY1)
    a.jae('wl_outside')
    a.emit(0x89, 0xf8)                      # mov eax, edi
    a.emit(0x2d); a.imm32(IY0)              # sub eax, IY0
    a.emit(0x31, 0xd2)                      # xor edx, edx
    a.emit(0xbb); a.imm32(ITEMH)            # mov ebx, ITEMH
    a.emit(0xf7, 0xf3)                      # div ebx
    a.emit(0x03, 0x05); a.imm32(LIST_TOP)   # add eax,[LIST_TOP]
    a.emit(0x3b, 0x05); a.imm32(MODE_CNT)   # cmp eax,[MODE_CNT]
    a.jae('wl_outside')
    a.emit(0x81, 0x7d, 0x08); a.imm32(0x201)
    a.je('wl_apply')
    a.mov_mem_eax(LIST_HOVER)
    a.jmp('wl_no')                          # let the game update its cursor from WM_MOUSEMOVE
    a.label('wl_apply')
    a.call('apply_sel')
    a.jmp('wl_yes')
    a.label('wl_outside')
    a.emit(0x81, 0x7d, 0x08); a.imm32(0x201)
    a.jne('wl_no')                          # WM_MOUSEMOVE outside: pass through (cursor moves)
    a.mov_mem_imm32(LIST_OPEN, 0)           # click outside closes the list
    a.jmp('wl_yes')
    # ---- wheel: move hover by one
    a.label('wl_wheel')
    a.emit(0x89, 0xc8)                      # mov eax, ecx
    a.emit(0xc1, 0xf8, 16)                  # sar eax, 16 (delta)
    a.emit(0x85, 0xc0)                      # test eax, eax
    a.mov_eax_mem(LIST_HOVER)
    a.js('wl_wh_down')
    a.emit(0x48)                            # dec eax
    a.jmp('wl_wh_clamp')
    a.label('wl_wh_down')
    a.emit(0x40)                            # inc eax
    a.label('wl_wh_clamp')
    a.emit(0x85, 0xc0)
    a.jns('wl_wh_c2')
    a.emit(0x31, 0xc0)
    a.label('wl_wh_c2')
    a.mov_edx_mem(MODE_CNT)
    a.emit(0x4a)                            # dec edx
    a.emit(0x39, 0xd0)                      # cmp eax, edx
    a.jle('wl_wh_c3')
    a.emit(0x89, 0xd0)                      # mov eax, edx
    a.label('wl_wh_c3')
    a.mov_mem_eax(LIST_HOVER)
    a.call('fix_top')
    a.jmp('wl_yes')
    # ---- keys: arrows / pgup / pgdn / home / end / enter / esc
    a.label('wl_keydown')
    a.emit(0x89, 0xcb)                      # mov ebx, ecx (vk)
    a.mov_eax_mem(LIST_HOVER)
    a.mov_edx_mem(MODE_CNT)
    a.emit(0x4a)                            # dec edx
    a.emit(0x80, 0xfb, 0x26); a.je('wl_k_up')
    a.emit(0x80, 0xfb, 0x28); a.je('wl_k_down')
    a.emit(0x80, 0xfb, 0x21); a.je('wl_k_pgup')
    a.emit(0x80, 0xfb, 0x22); a.je('wl_k_pgdn')
    a.emit(0x80, 0xfb, 0x24); a.je('wl_k_home')
    a.emit(0x80, 0xfb, 0x23); a.je('wl_k_end')
    a.emit(0x80, 0xfb, 0x0d); a.je('wl_k_enter')
    a.emit(0x80, 0xfb, 0x1b); a.je('wl_k_esc')
    a.jmp('wl_no')
    a.label('wl_k_up'); a.emit(0x48); a.jmp('wl_k_clamp')
    a.label('wl_k_down'); a.emit(0x40); a.jmp('wl_k_clamp')
    a.label('wl_k_pgup'); a.emit(0x2d); a.imm32(NVIS); a.jmp('wl_k_clamp')
    a.label('wl_k_pgdn'); a.emit(0x05); a.imm32(NVIS); a.jmp('wl_k_clamp')
    a.label('wl_k_home'); a.emit(0x31, 0xc0); a.jmp('wl_k_clamp')
    a.label('wl_k_end'); a.emit(0x89, 0xd0); a.jmp('wl_k_clamp')
    a.label('wl_k_clamp')
    a.emit(0x85, 0xc0)
    a.jns('wl_k_c2')
    a.emit(0x31, 0xc0)
    a.label('wl_k_c2')
    a.emit(0x39, 0xd0)                      # cmp eax, edx
    a.jle('wl_k_c3')
    a.emit(0x89, 0xd0)
    a.label('wl_k_c3')
    a.mov_mem_eax(LIST_HOVER)
    a.mov_mem_ebx(SWALLOW)
    a.call('fix_top')
    a.jmp('wl_yes')
    a.label('wl_k_enter')
    a.mov_mem_ebx(SWALLOW)
    a.mov_eax_mem(LIST_HOVER)
    a.call('apply_sel')
    a.jmp('wl_yes')
    a.label('wl_k_esc')
    a.mov_mem_ebx(SWALLOW)
    a.mov_mem_imm32(LIST_OPEN, 0)
    a.jmp('wl_yes')
    a.label('wl_yes')
    a.mov_eax_imm(1)
    a.jmp('wl_exit')
    a.label('wl_no')
    a.emit(0x31, 0xc0)                      # xor eax, eax
    a.label('wl_exit')
    a.emit(0x5f, 0x5e, 0x5b)                # pop edi, esi, ebx
    a.emit(0x5d)                            # pop ebp
    a.emit(0xc2, 12, 0)                     # ret 12


# ---------------------------------------------------------------- resolution list overlay draw
def build_listui(a):
    def mov_label(op, label):
        a.emit(op); a.fix.append(('abs32', len(a.b), label)); a.emit(0, 0, 0, 0)

    # quad_solid(x0,y0,x1,y1,color): filled screen-space rect in logical 800x600 coords
    a.label('quad_solid')
    a.emit(0x55, 0x8b, 0xec)                # push ebp; mov ebp, esp
    a.emit(0x60)                            # pushad
    a.mov_eax_mem(DEV_PTR)
    a.emit(0x85, 0xc0)
    a.je('qs_exit')
    # save VS
    a.emit(0x8b, 0x10)                      # edx = vtable
    a.emit(0x8d, 0x0d); a.imm32(QSAVE_VS); a.emit(0x51)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x134)      # GetVertexShader
    # save render states (13)
    mov_label(0xbe, 'qs_rstate_ids')
    a.mov_edi_imm(QSAVE_R)
    a.emit(0xbb); a.imm32(13)
    a.label('qs_sr')
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0x57)                            # push edi (pValue)
    a.emit(0xff, 0x36)                      # push [esi] (State)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xcc)       # GetRenderState
    a.emit(0x83, 0xc6, 4, 0x83, 0xc7, 4, 0x4b)
    a.jne('qs_sr')
    # save texture stage states (7)
    mov_label(0xbe, 'qs_tss_pairs')
    a.mov_edi_imm(QSAVE_T)
    a.emit(0xbb); a.imm32(7)
    a.label('qs_st')
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0x57)
    a.emit(0xff, 0x76, 0x04)                # Type
    a.emit(0xff, 0x36)                      # Stage
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xf8)       # GetTextureStageState
    a.emit(0x83, 0xc6, 8, 0x83, 0xc7, 4, 0x4b)
    a.jne('qs_st')
    # set render states (13 pairs)
    mov_label(0xbe, 'qs_rset')
    a.emit(0xbb); a.imm32(13)
    a.label('qs_rset_l')
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0xff, 0x76, 0x04)                # Value
    a.emit(0xff, 0x36)                      # State
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xc8)       # SetRenderState
    a.emit(0x83, 0xc6, 8, 0x4b)
    a.jne('qs_rset_l')
    # set texture stage states (7 triples)
    mov_label(0xbe, 'qs_tss_set')
    a.emit(0xbb); a.imm32(7)
    a.label('qs_tset_l')
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0xff, 0x76, 0x08)                # Value
    a.emit(0xff, 0x76, 0x04)                # Type
    a.emit(0xff, 0x36)                      # Stage
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xfc)       # SetTextureStageState
    a.emit(0x83, 0xc6, 12, 0x4b)
    a.jne('qs_tset_l')
    # FVF XYZRHW|DIFFUSE
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0x6a, 0x44)                      # push 0x44
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x130)      # SetVertexShader
    # vertex coords: fx0 -> QV+0, fx1 -> QV+20, fy0 -> QV+4, fy1 -> QSAVE_TMP+4
    a.emit(0xdb, 0x45, 0x08)                # fild [ebp+8] x0
    a.emit(0xd8, 0x0d); a.imm32(SX)
    a.emit(0xd9, 0x1d); a.imm32(QV)
    a.emit(0xdb, 0x45, 0x10)                # fild [ebp+16] x1
    a.emit(0xd8, 0x0d); a.imm32(SX)
    a.emit(0xd9, 0x1d); a.imm32(QV + 20)
    a.emit(0xdb, 0x45, 0x0c)                # fild [ebp+12] y0
    a.emit(0xd8, 0x0d); a.imm32(SY)
    a.emit(0xd9, 0x1d); a.imm32(QV + 4)
    a.emit(0xdb, 0x45, 0x14)                # fild [ebp+20] y1
    a.emit(0xd8, 0x0d); a.imm32(SY)
    a.emit(0xd9, 0x1d); a.imm32(QSAVE_TMP + 4)
    # v0(x0,y0) v1(x1,y0) v2(x0,y1) v3(x1,y0) v4(x1,y1) v5(x0,y1)
    a.emit(0xa1); a.imm32(QV + 4)           # fy0
    a.emit(0xa3); a.imm32(QV + 24)          # v1.y
    a.emit(0xa3); a.imm32(QV + 64)          # v3.y
    a.emit(0xa1); a.imm32(QV + 0)           # fx0
    a.emit(0xa3); a.imm32(QV + 40)          # v2.x
    a.emit(0xa3); a.imm32(QV + 100)         # v5.x
    a.emit(0xa1); a.imm32(QV + 20)          # fx1
    a.emit(0xa3); a.imm32(QV + 60)          # v3.x
    a.emit(0xa3); a.imm32(QV + 80)          # v4.x
    a.emit(0xa1); a.imm32(QSAVE_TMP + 4)    # fy1
    a.emit(0xa3); a.imm32(QV + 44)          # v2.y
    a.emit(0xa3); a.imm32(QV + 84)          # v4.y
    a.emit(0xa3); a.imm32(QV + 104)         # v5.y
    a.emit(0x8b, 0x45, 0x18)                # eax = color
    for off in range(0, 120, 20):
        a.emit(0xc7, 0x05); a.imm32(QV + off + 8); a.imm32(0)
        a.emit(0xc7, 0x05); a.imm32(QV + off + 12); a.imm32(0x3f800000)
        a.emit(0xa3); a.imm32(QV + off + 16)
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0x6a, 20)
    a.emit(0x68); a.imm32(QV)
    a.emit(0x6a, 2)
    a.emit(0x6a, 4)                         # D3DPT_TRIANGLELIST
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x120)      # DrawPrimitiveUP
    # restore VS
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0xff, 0x35); a.imm32(QSAVE_VS)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x130)
    # restore texture stage states
    mov_label(0xbe, 'qs_tss_pairs')
    a.mov_edi_imm(QSAVE_T)
    a.emit(0xbb); a.imm32(7)
    a.label('qs_tres')
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0xff, 0x37)                      # Value
    a.emit(0xff, 0x76, 0x04)                # Type
    a.emit(0xff, 0x36)                      # Stage
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xfc)
    a.emit(0x83, 0xc6, 8, 0x83, 0xc7, 4, 0x4b)
    a.jne('qs_tres')
    # restore render states
    mov_label(0xbe, 'qs_rstate_ids')
    a.mov_edi_imm(QSAVE_R)
    a.emit(0xbb); a.imm32(13)
    a.label('qs_rres')
    a.mov_eax_mem(DEV_PTR); a.emit(0x8b, 0x10)
    a.emit(0xff, 0x37)                      # Value
    a.emit(0xff, 0x36)                      # State
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xc8)
    a.emit(0x83, 0xc6, 4, 0x83, 0xc7, 4, 0x4b)
    a.jne('qs_rres')
    a.label('qs_exit')
    a.emit(0x61)                            # popad
    a.emit(0x5d)                            # pop ebp
    a.emit(0xc2, 20, 0)                     # ret 20
    # data tables
    a.label('qs_rstate_ids')
    for v in (7, 14, 15, 19, 20, 22, 23, 24, 25, 27, 28, 52, 168):
        a.imm32(v)
    a.label('qs_rset')
    for st, val in ((7, 0), (14, 0), (15, 0), (19, 5), (20, 6), (22, 3), (23, 8),
                    (24, 0), (25, 8), (27, 1), (28, 0), (52, 0), (168, 0xffffffff)):
        a.imm32(st); a.imm32(val)
    a.label('qs_tss_pairs')
    for st, ty in ((0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6), (1, 1)):
        a.imm32(st); a.imm32(ty)
    a.label('qs_tss_set')
    for st, ty, val in ((0, 1, 2), (0, 2, 0), (0, 3, 0), (0, 4, 2), (0, 5, 0), (0, 6, 0), (1, 1, 1)):
        a.imm32(st); a.imm32(ty); a.imm32(val)

    # draw_list: resolution popup drawn from the options screen after the last row
    a.label('draw_list')
    a.emit(0x60)                            # pushad
    a.emit(0x83, 0x3d); a.imm32(LIST_OPEN); a.emit(0)
    a.je('dl_exit')
    # panel: border + fill
    a.push(0xFFE6B236); a.push(PY1); a.push(PX1); a.push(PY0); a.push(PX0); a.call('quad_solid')
    a.push(0xF00A1A36); a.push(PY1 - 2); a.push(PX1 - 2); a.push(PY0 + 2); a.push(PX0 + 2); a.call('quad_solid')
    # scrollbar
    a.mov_eax_mem(MODE_CNT)
    a.emit(0x83, 0xf8, NVIS)
    a.jbe('dl_noscroll')
    a.push(0x30FFFFFF); a.push(SCY1); a.push(SCX1); a.push(SCY0); a.push(SCX0); a.call('quad_solid')
    a.emit(0xb8); a.imm32((SCY1 - SCY0) * NVIS)
    a.emit(0x31, 0xd2)                      # xor edx, edx
    a.mov_ebx_mem(MODE_CNT)
    a.emit(0xf7, 0xf3)                      # div ebx -> thumbH
    a.emit(0x83, 0xf8, 18)
    a.jae('dl_th_ok')
    a.emit(0xb8); a.imm32(18)
    a.label('dl_th_ok')
    a.emit(0x89, 0xc6)                      # mov esi, eax (thumbH)
    a.mov_ecx_imm(SCY1 - SCY0)
    a.emit(0x29, 0xc1)                      # sub ecx, eax
    a.emit(0x0f, 0xaf, 0x0d); a.imm32(LIST_TOP)   # imul ecx,[LIST_TOP]
    a.emit(0x89, 0xc8)                      # mov eax, ecx
    a.emit(0x31, 0xd2)                      # xor edx, edx
    a.mov_ebx_mem(MODE_CNT)
    a.emit(0x83, 0xeb, NVIS)                # sub ebx, NVIS
    a.emit(0xf7, 0xf3)                      # div ebx -> offset
    a.emit(0x05); a.imm32(SCY0)             # add eax, SCY0 (thumbY)
    a.emit(0x8d, 0x0c, 0x30)                # lea ecx,[eax+esi] (thumbY+thumbH)
    a.emit(0x68); a.imm32(0xFFE6B236)       # color
    a.emit(0x51)                            # y1
    a.emit(0x68); a.imm32(SCX1)             # x1
    a.emit(0x50)                            # y0
    a.emit(0x68); a.imm32(SCX0)             # x0
    a.call('quad_solid')
    a.label('dl_noscroll')
    # row highlight bars
    a.emit(0x31, 0xf6)                      # xor esi, esi
    a.label('dl_row')
    a.emit(0x83, 0xfe, NVIS)                # cmp esi, NVIS
    a.jae('dl_text')
    a.mov_eax_mem(LIST_TOP)
    a.emit(0x01, 0xf0)                      # add eax, esi
    a.emit(0x3b, 0x05); a.imm32(MODE_CNT)
    a.jae('dl_text')
    a.emit(0x6b, 0xfe, ITEMH)               # imul edi, esi, ITEMH
    a.emit(0x81, 0xc7); a.imm32(IY0)        # add edi, IY0 (itemY)
    a.emit(0x3b, 0x05); a.imm32(CUR_RES)
    a.jne('dl_nosel')
    a.push(0x50E6B236)
    a.emit(0x8d, 0x4f, ITEMH)               # lea ecx,[edi+ITEMH]
    a.emit(0x51)
    a.push(LX1)
    a.emit(0x57)                            # push edi
    a.push(LX0)
    a.call('quad_solid')
    a.push(0xFFE6B236)
    a.emit(0x8d, 0x4f, ITEMH)
    a.emit(0x51)
    a.push(LX0 + 4)
    a.emit(0x57)
    a.push(LX0)
    a.call('quad_solid')
    a.label('dl_nosel')
    a.mov_eax_mem(LIST_TOP)
    a.emit(0x01, 0xf0)
    a.emit(0x3b, 0x05); a.imm32(LIST_HOVER)
    a.jne('dl_nohover')
    a.push(0x26FFFFFF)
    a.emit(0x8d, 0x4f, ITEMH)
    a.emit(0x51)
    a.push(LX1)
    a.emit(0x57)
    a.push(LX0)
    a.call('quad_solid')
    a.label('dl_nohover')
    a.emit(0x46)                            # inc esi
    a.jmp('dl_row')
    # item texts
    a.label('dl_text')
    a.emit(0x31, 0xf6)                      # xor esi, esi
    a.label('dl_trow')
    a.emit(0x83, 0xfe, NVIS)                # cmp esi, NVIS
    a.jae('dl_exit')
    a.mov_eax_mem(LIST_TOP)
    a.emit(0x01, 0xf0)
    a.emit(0x3b, 0x05); a.imm32(MODE_CNT)
    a.jae('dl_exit')
    a.call('format_res')                    # eax=idx, TMPSTR filled
    a.emit(0x89, 0xc3)                      # mov ebx, eax (idx)
    a.emit(0x8b, 0x14, 0xdd); a.imm32(MEXT)        # edx = width
    a.emit(0x8b, 0x0c, 0xdd); a.imm32(MEXT + 4)    # ecx = height
    # x = 525 - width/2
    a.emit(0xb8); a.imm32(525)
    a.emit(0xd1, 0xfa)                      # sar edx, 1
    a.emit(0x29, 0xd0)                      # sub eax, edx
    a.emit(0xa3); a.imm32(QSAVE_TMP)
    # y = IY0 + esi*ITEMH + max(0,(ITEMH-height)/2)
    a.emit(0x6b, 0xc6, ITEMH)               # imul eax, esi, ITEMH
    a.emit(0x05); a.imm32(IY0)
    a.emit(0xba); a.imm32(ITEMH)            # mov edx, ITEMH
    a.emit(0x29, 0xca)                      # sub edx, ecx
    a.emit(0xd1, 0xfa)                      # sar edx, 1
    a.emit(0x85, 0xd2, 0x79, 0x02, 0x31, 0xd2)   # test edx,edx; jns +2; xor edx,edx
    a.emit(0x01, 0xd0)                      # add eax, edx
    a.emit(0xa3); a.imm32(QSAVE_TMP + 4)
    # color
    a.mov_ecx_imm(0xffffffff)
    a.emit(0x3b, 0x1d); a.imm32(CUR_RES)    # cmp ebx,[CUR_RES]
    a.je('dl_hl')
    a.emit(0x3b, 0x1d); a.imm32(LIST_HOVER)
    a.jne('dl_col')
    a.label('dl_hl')
    a.mov_ecx_imm(0xfff5ff82)
    a.label('dl_col')
    a.push(1)
    a.push(TMPSTR)
    a.emit(0x51)                            # push ecx (color)
    a.emit(0xdb, 0x05); a.imm32(QSAVE_TMP + 4)    # fild y (integer bits)
    a.emit(0x83, 0xec, 4, 0xd9, 0x1c, 0x24)       # sub esp,4; fstp [esp]
    a.emit(0xdb, 0x05); a.imm32(QSAVE_TMP)        # fild x
    a.emit(0x83, 0xec, 4, 0xd9, 0x1c, 0x24)
    a.push(2)
    a.mov_ecx_mem(0x494d50)
    a.call(0x416780)
    a.emit(0x46)                            # inc esi
    a.jmp('dl_trow')
    a.label('dl_exit')
    a.emit(0x61)                            # popad
    a.emit(0xc3)


# ---------------------------------------------------------------- 2.5 sliders: logic
def build_sliders(a):
    def imm_lbl(v):
        a.fix.append(('abs32', len(a.b), v)); a.emit(0, 0, 0, 0)
    # slider_set_x: ecx=row k (0..1), edx=logical x -> quantize, store, apply
    a.label('slider_set_x')
    a.emit(0x60)                            # pushad
    a.emit(0x89, 0xcb)                      # mov ebx, ecx (k)
    a.emit(0x81, 0xfa); a.imm32(SL_TRACK0)  # cmp edx, track left
    a.jge('ssx_lo')
    a.mov_edx_imm(SL_TRACK0)
    a.label('ssx_lo')
    a.emit(0x81, 0xfa); a.imm32(SL_TRACK0 + SL_KNOB_TRAVEL)   # cmp edx, track right
    a.jle('ssx_hi')
    a.mov_edx_imm(SL_TRACK0 + SL_KNOB_TRAVEL)
    a.label('ssx_hi')
    a.emit(0x89, 0xd0)                      # mov eax, edx
    a.emit(0x2d); a.imm32(SL_TRACK0)        # sub eax, track left
    a.emit(0x8b, 0x0c, 0x9d); imm_lbl('tbl_n')         # mov ecx, [ebx*4+tbl_n]
    a.emit(0x0f, 0xaf, 0xc1)                # imul eax, ecx
    a.emit(0x05); a.imm32(SL_KNOB_TRAVEL // 2)   # add eax, TRAVEL/2 (round)
    a.emit(0x31, 0xd2)                      # xor edx, edx
    a.mov_ecx_imm(SL_KNOB_TRAVEL)
    a.emit(0xf7, 0xf1)                      # div ecx -> idx
    a.emit(0x0f, 0xaf, 0x04, 0x9d); imm_lbl('tbl_step')   # imul eax, [ebx*4+tbl_step]
    a.emit(0x03, 0x04, 0x9d); imm_lbl('tbl_min')          # add eax, [ebx*4+tbl_min]
    a.emit(0x89, 0x04, 0x9d); a.imm32(SET_BASE)           # mov [ebx*4+SET_BASE], eax
    # apply: k==1 -> cursor scale
    a.emit(0x83, 0xfb, 1)
    a.jne('ssx_done')
    a.call('apply_cursor_scale')
    a.label('ssx_done')
    a.emit(0x61, 0xc3)                      # popad; ret

    # slider_drag(msg, wParam, lParam) -> eax=1 if consumed (stdcall)
    a.label('slider_drag')
    a.emit(0x55, 0x8b, 0xec)                # push ebp; mov ebp, esp
    a.emit(0x53, 0x56, 0x57)                # push ebx, esi, edi
    a.emit(0x83, 0x3d); a.imm32(DRAG); a.emit(0)
    a.je('sd_no')
    a.emit(0x8b, 0x45, 0x08)                # eax = msg
    a.emit(0x3d); a.imm32(0x202)            # WM_LBUTTONUP
    a.je('sd_up')
    a.emit(0x3d); a.imm32(0x200)            # WM_MOUSEMOVE
    a.jne('sd_no')
    a.emit(0xf7, 0x45, 0x0c); a.imm32(1)    # test [ebp+0xc], MK_LBUTTON
    a.je('sd_no')
    a.mov_ecx_mem(DRAG)
    a.emit(0x49)                            # dec ecx (k)
    a.emit(0x8b, 0x55, 0x10)                # edx = lParam
    a.emit(0x0f, 0xb7, 0xd2)                # movzx edx, dx (x)
    a.call('slider_set_x')
    a.jmp('sd_no')                          # pass through: cursor keeps moving
    a.label('sd_up')
    a.mov_mem_imm32(DRAG, 0)
    a.call('write_cfg')
    a.mov_eax_imm(1)
    a.jmp('sd_exit')
    a.label('sd_no')
    a.emit(0x31, 0xc0)
    a.label('sd_exit')
    a.emit(0x5f, 0x5e, 0x5b)                # pop edi, esi, ebx
    a.emit(0x5d)                            # pop ebp
    a.emit(0xc2, 12, 0)                     # ret 12

    # slider tables (in code section; addresses resolved via abs32 fixups)
    a.label('tbl_n'); [a.imm32(v) for v in SL_CNT]
    a.label('tbl_min'); [a.imm32(v) for v in SL_MIN]
    a.label('tbl_step'); [a.imm32(v) for v in SL_STEP]


# ---------------------------------------------------------------- mouse hook
def build_mouse(a):
    a.label('wndhook')
    a.emit(0x55)                    # push ebp
    a.emit(0x8b, 0xec)              # mov ebp, esp
    a.emit(0x81, 0xec, 0x8c, 0, 0, 0)  # sub esp, 0x8c
    a.emit(0x50, 0x51, 0x52, 0x56, 0x57)  # push eax,ecx,edx,esi,edi
    a.emit(0x8b, 0x45, 0x0c)        # mov eax, [ebp+0xc] (msg)
    a.emit(0x2d, 0x00, 0x02, 0, 0)  # sub eax, 0x200
    a.emit(0x83, 0xf8, 0x0c)        # cmp eax, 0xc
    a.ja('wm_skip')
    a.emit(0x83, 0xf8, 0x0a)        # cmp eax, 0xa (WM_MOUSEWHEEL: screen coords)
    a.je('wm_skip')
    a.emit(0x83, 0xec, 0x10)        # sub esp, 0x10 (RECT buffer)
    a.emit(0x8d, 0x0c, 0x24)        # lea ecx, [esp]
    a.emit(0x51)                    # push ecx
    a.emit(0xff, 0x75, 0x08)        # push [ebp+8] (hwnd)
    a.call_mem(0x4861a4)            # GetClientRect
    a.emit(0x8b, 0x45, 0x14)        # mov eax, [ebp+0x14] (lParam)
    a.emit(0x0f, 0xb7, 0xf0)        # movzx esi, ax
    a.emit(0x89, 0xc7)              # mov edi, eax
    a.emit(0xc1, 0xef, 0x10)        # shr edi, 16
    a.emit(0x8b, 0x4c, 0x24, 0x08)  # mov ecx, [esp+8] (right)
    a.emit(0x85, 0xc9)
    a.je('wm_free')
    a.emit(0x8b, 0x44, 0x24, 0x0c)  # mov eax, [esp+0xc] (bottom)
    a.emit(0x85, 0xc0)
    a.je('wm_free')
    a.emit(0x89, 0xf0)              # mov eax, esi
    a.mov_ecx_imm(800)
    a.emit(0xf7, 0xe1)              # mul ecx
    a.emit(0x8b, 0x4c, 0x24, 0x08)  # mov ecx, [esp+8]
    a.emit(0xf7, 0xf1)              # div ecx
    a.emit(0x89, 0xc6)              # mov esi, eax
    a.emit(0x89, 0xf8)              # mov eax, edi
    a.mov_ecx_imm(600)
    a.emit(0xf7, 0xe1)              # mul ecx
    a.emit(0x8b, 0x4c, 0x24, 0x0c)  # mov ecx, [esp+0xc]
    a.emit(0xf7, 0xf1)              # div ecx
    a.emit(0x89, 0xc7)              # mov edi, eax
    # ---- mouse speed: new cursor = old + (physical delta) * speed% (clamped to 800x600)
    a.emit(0x83, 0x3d); a.imm32(SET_MS); a.emit(100)
    a.je('ms_off')
    a.emit(0x89, 0x35); a.imm32(MS_RAWX)    # mov [MS_RAWX], esi
    a.emit(0x89, 0x3d); a.imm32(MS_RAWY)    # mov [MS_RAWY], edi
    a.emit(0x83, 0x3d); a.imm32(MS_OK); a.emit(0)
    a.jne('ms_apply')
    a.emit(0x89, 0x35); a.imm32(MS_PREVX)
    a.emit(0x89, 0x35); a.imm32(MS_CURX)
    a.emit(0x89, 0x3d); a.imm32(MS_PREVY)
    a.emit(0x89, 0x3d); a.imm32(MS_CURY)
    a.mov_mem_imm32(MS_OK, 1)
    a.label('ms_apply')
    # X
    a.emit(0x89, 0xf0)                    # mov eax, esi (raw X)
    a.emit(0x2b, 0x05); a.imm32(MS_PREVX) # sub eax,[MS_PREVX]
    a.emit(0x0f, 0xaf, 0x05); a.imm32(SET_MS)  # imul eax,[SET_MS]
    a.emit(0x99)                          # cdq
    a.mov_ecx_imm(100)
    a.emit(0xf7, 0xf9)                    # idiv ecx
    a.emit(0x03, 0x05); a.imm32(MS_CURX)  # add eax,[MS_CURX]
    a.emit(0x85, 0xc0)
    a.jns('ms_x1')
    a.emit(0x31, 0xc0)
    a.label('ms_x1')
    a.emit(0x3d); a.imm32(799)
    a.jle('ms_x2')
    a.mov_eax_imm(799)
    a.label('ms_x2')
    a.mov_mem_eax(MS_CURX)
    a.emit(0x89, 0xc6)                    # esi = cursor X
    a.emit(0x8b, 0x05); a.imm32(MS_RAWX)
    a.mov_mem_eax(MS_PREVX)
    # Y
    a.emit(0x8b, 0x05); a.imm32(MS_RAWY)  # mov eax,[MS_RAWY]
    a.emit(0x2b, 0x05); a.imm32(MS_PREVY)
    a.emit(0x0f, 0xaf, 0x05); a.imm32(SET_MS)
    a.emit(0x99)
    a.mov_ecx_imm(100)
    a.emit(0xf7, 0xf9)
    a.emit(0x03, 0x05); a.imm32(MS_CURY)
    a.emit(0x85, 0xc0)
    a.jns('ms_y1')
    a.emit(0x31, 0xc0)
    a.label('ms_y1')
    a.emit(0x3d); a.imm32(599)
    a.jle('ms_y2')
    a.mov_eax_imm(599)
    a.label('ms_y2')
    a.mov_mem_eax(MS_CURY)
    a.emit(0x89, 0xc7)                    # edi = cursor Y
    a.emit(0x8b, 0x05); a.imm32(MS_RAWY)
    a.mov_mem_eax(MS_PREVY)
    a.jmp('ms_done')
    a.label('ms_off')
    a.mov_mem_imm32(MS_OK, 0)
    a.label('ms_done')
    a.emit(0xc1, 0xe7, 0x10)        # shl edi, 16
    a.emit(0x09, 0xf7)              # or edi, esi
    a.emit(0x89, 0x7d, 0x14)        # mov [ebp+0x14], edi
    a.label('wm_free')
    a.emit(0x83, 0xc4, 0x10)        # add esp, 0x10
    a.label('wm_skip')
    a.emit(0x5f, 0x5e, 0x5a, 0x59, 0x58)  # pop edi,esi,edx,ecx,eax
    # never minimize/pause on focus loss (window stays on screen in both modes)
    a.emit(0x8b, 0x45, 0x0c)            # eax = msg
    a.emit(0x3d); a.imm32(0x6)          # WM_ACTIVATE
    a.je('wm_chk_act')
    a.emit(0x3d); a.imm32(0x8)          # WM_KILLFOCUS
    a.je('wm_kill')
    a.emit(0x3d); a.imm32(0x86)         # WM_NCACTIVATE
    a.je('wm_chk_act')
    a.emit(0x3d); a.imm32(0x1c)         # WM_ACTIVATEAPP
    a.jne('wm_act_ok')
    a.emit(0x83, 0x7d, 0x10, 0)         # cmp dword [ebp+0x10], 0 (wParam)
    a.je('wm_kill')
    a.jmp('wm_act_ok')
    a.label('wm_chk_act')
    a.emit(0x83, 0x7d, 0x10, 0)         # WA_INACTIVE?
    a.jne('wm_act_ok')
    a.label('wm_kill')
    a.emit(0xc7, 0x45, 0x0c); a.imm32(0)   # mov dword [ebp+0x0c], WM_NULL
    a.jmp('wm_pass')
    a.label('wm_act_ok')
    # resolution list overlay: consume mouse/keys while it is open
    a.emit(0xff, 0x75, 0x14)            # push [ebp+0x14] lParam
    a.emit(0xff, 0x75, 0x10)            # push [ebp+0x10] wParam
    a.emit(0xff, 0x75, 0x0c)            # push [ebp+0x0c] msg
    a.call('wnd_list')                  # stdcall, cleans 12 bytes
    a.emit(0x85, 0xc0)                  # test eax, eax
    a.je('wm_not_list')
    a.emit(0xc7, 0x45, 0x0c); a.imm32(0)   # mov dword [ebp+0x0c], WM_NULL
    a.jmp(0x436389)
    a.label('wm_not_list')
    # slider drag: updates value while mouse is held, swallows the release
    a.emit(0xff, 0x75, 0x14)
    a.emit(0xff, 0x75, 0x10)
    a.emit(0xff, 0x75, 0x0c)
    a.call('slider_drag')
    a.emit(0x85, 0xc0)
    a.je('wm_pass')
    a.emit(0xc7, 0x45, 0x0c); a.imm32(0)   # mov dword [ebp+0x0c], WM_NULL
    a.label('wm_pass')
    a.jmp(0x436389)


# ---------------------------------------------------------------- native-resolution renderer
def build_d3d_prepare(a):
    """Called instead of writing 800x600 into D3DPRESENT_PARAMETERS.
    Sets backbuffer to the selected window resolution and computes 2D scale factors."""
    a.label('d3d_prepare')
    a.emit(0x60)                            # pushad
    a.mov_edx_mem(CUR_RES)
    a.emit(0x8b, 0x0c, 0x95); a.imm32(MODE_W)   # mov ecx,[edx*4+MODE_W]
    a.emit(0x89, 0x0d); a.imm32(TARGET_W)
    a.emit(0x89, 0x0d); a.imm32(0x494f30)   # BackBufferWidth
    a.emit(0x8b, 0x0c, 0x95); a.imm32(MODE_H)   # mov ecx,[edx*4+MODE_H]
    a.emit(0x89, 0x0d); a.imm32(TARGET_H)
    a.emit(0x89, 0x0d); a.imm32(0x494f34)   # BackBufferHeight
    # SX = W / 800, ISX = 1 / SX
    a.emit(0xdb, 0x05); a.imm32(TARGET_W)   # fild dword [TARGET_W]
    a.emit(0xd8, 0x35); a.imm32(F800)       # fdiv dword [F800]
    a.emit(0xd9, 0x1d); a.imm32(SX)         # fstp dword [SX]
    a.emit(0xd9, 0xe8)                      # fld1
    a.emit(0xd8, 0x35); a.imm32(SX)         # fdiv dword [SX]
    a.emit(0xd9, 0x1d); a.imm32(ISX)        # fstp dword [ISX]
    # SY = H / 600, ISY = 1 / SY
    a.emit(0xdb, 0x05); a.imm32(TARGET_H)
    a.emit(0xd8, 0x35); a.imm32(F600)
    a.emit(0xd9, 0x1d); a.imm32(SY)
    a.emit(0xd9, 0xe8)
    a.emit(0xd8, 0x35); a.imm32(SY)
    a.emit(0xd9, 0x1d); a.imm32(ISY)
    a.emit(0x61)                            # popad
    a.emit(0xc3)                            # ret


def _build_draw2d(a, label, indexed):
    """Replacement for DrawPrimitive (indexed=False) / DrawIndexedPrimitive (indexed=True).
    For XYZRHW (2D) vertex buffers, scales x,y by backbuffer/800x600,
    draws, then restores the original vertices. Non-2D FVF passes through."""
    sfx = '_i' if indexed else ''
    def lab(n):
        return n + sfx
    vt = 0x11c if indexed else 0x118
    a.label(label)
    a.emit(0x55, 0x8b, 0xec)                # push ebp; mov ebp, esp
    a.emit(0x53, 0x56, 0x57)                # push ebx, esi, edi
    a.emit(0x83, 0xec, 0x30)                # sub esp, 0x30
    # locals: -0x10 handle, -0x14 vb, -0x18 stride, -0x1c data,
    #         -0x20 count, -0x24 offset, -0x28 size, -0x2c dev, -0x30 result
    a.emit(0x8b, 0x45, 0x08)                # eax = device
    a.emit(0x89, 0x45, 0xd4)                # [ebp-0x2c] = device
    a.emit(0x8b, 0x10)                      # edx = vtable
    a.emit(0x8d, 0x4d, 0xf0); a.emit(0x51)  # lea ecx,[ebp-0x10]; push ecx
    a.emit(0x50)                            # push eax
    a.emit(0xff, 0x92); a.imm32(0x134)      # call [edx+0x134] GetVertexShader
    a.emit(0x85, 0xc0); a.jl(lab('dp_exit'))
    a.emit(0xf7, 0x45, 0xf0); a.imm32(4)    # test dword [ebp-0x10], D3DFVF_XYZRHW
    a.je(lab('dp_call_orig'))
    # GetStreamSource(0, &vb, &stride)
    a.emit(0x8b, 0x45, 0xd4); a.emit(0x8b, 0x10)
    a.emit(0x8d, 0x4d, 0xe8); a.emit(0x51)  # &stride
    a.emit(0x8d, 0x4d, 0xec); a.emit(0x51)  # &vb
    a.emit(0x6a, 0); a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x150)      # call [edx+0x150] GetStreamSource
    a.emit(0x85, 0xc0); a.jl(lab('dp_call_orig'))
    a.emit(0x83, 0x7d, 0xec, 0); a.je(lab('dp_call_orig'))   # vb == NULL
    a.emit(0x83, 0x7d, 0xe8, 8); a.jb(lab('dp_call_orig'))   # stride < 8
    if indexed:
        # offset = MinVertexIndex * stride, count = NumVertices
        a.emit(0x8b, 0x45, 0x10)            # MinVertexIndex
        a.emit(0x0f, 0xaf, 0x45, 0xe8)
        a.emit(0x89, 0x45, 0xdc)
        a.emit(0x8b, 0x45, 0x14)            # NumVertices
        a.emit(0x89, 0x45, 0xe0)
    else:
        # vertex count by primitive type
        a.emit(0x8b, 0x45, 0x0c)            # eax = type
        a.emit(0x8b, 0x4d, 0x14)            # ecx = primCount
        a.emit(0x83, 0xf8, 4); a.je(lab('dp_tri_list'))
        a.emit(0x83, 0xf8, 5); a.je(lab('dp_strip'))
        a.emit(0x83, 0xf8, 6); a.je(lab('dp_strip'))
        a.emit(0x83, 0xf8, 2); a.je(lab('dp_line_list'))
        a.emit(0x83, 0xf8, 3); a.je(lab('dp_line_strip'))
        a.emit(0x83, 0xf8, 1); a.je(lab('dp_have_count'))
        a.jmp(lab('dp_call_orig'))
        a.label(lab('dp_tri_list'))
        a.emit(0x6b, 0xc9, 3); a.jmp(lab('dp_have_count'))
        a.label(lab('dp_strip'))
        a.emit(0x83, 0xc1, 2); a.jmp(lab('dp_have_count'))
        a.label(lab('dp_line_list'))
        a.emit(0xd1, 0xe1); a.jmp(lab('dp_have_count'))
        a.label(lab('dp_line_strip'))
        a.emit(0x41)                        # inc ecx
        a.label(lab('dp_have_count'))
        a.emit(0x89, 0x4d, 0xe0)            # [ebp-0x20] = count
        # offset = StartVertex * stride
        a.emit(0x8b, 0x45, 0x10)            # startVertex
        a.emit(0x0f, 0xaf, 0x45, 0xe8)
        a.emit(0x89, 0x45, 0xdc)            # offset
    # size = count * stride
    a.emit(0x8b, 0x45, 0xe0)
    a.emit(0x0f, 0xaf, 0x45, 0xe8)
    a.emit(0x89, 0x45, 0xd8)                # size
    # Lock(offset, size, &data, 0)
    a.emit(0x8b, 0x45, 0xec); a.emit(0x8b, 0x10)
    a.emit(0x6a, 0)                         # Flags
    a.emit(0x8d, 0x4d, 0xe4); a.emit(0x51)  # &data ([ebp-0x1c])
    a.emit(0xff, 0x75, 0xd8)                # size
    a.emit(0xff, 0x75, 0xdc)                # offset
    a.emit(0x50)
    a.emit(0xff, 0x52, 0x2c)                # call [edx+0x2c] Lock
    a.emit(0x85, 0xc0); a.jl(lab('dp_call_orig'))
    # scale
    a.emit(0x8b, 0x7d, 0xe4)                # edi = data
    a.emit(0x8b, 0x4d, 0xe0)                # ecx = count
    a.emit(0x8b, 0x5d, 0xe8)                # ebx = stride
    a.label(lab('dp_scale'))
    a.emit(0xd9, 0x07)                      # fld dword [edi]
    a.emit(0xd8, 0x0d); a.imm32(SX)         # fmul dword [SX]
    a.emit(0xd9, 0x1f)                      # fstp dword [edi]
    a.emit(0xd9, 0x47, 0x04)                # fld dword [edi+4]
    a.emit(0xd8, 0x0d); a.imm32(SY)         # fmul dword [SY]
    a.emit(0xd9, 0x5f, 0x04)                # fstp dword [edi+4]
    a.emit(0x01, 0xdf)                      # add edi, ebx
    a.emit(0x49)                            # dec ecx
    a.jne(lab('dp_scale'))
    # Unlock
    a.emit(0x8b, 0x45, 0xec); a.emit(0x8b, 0x10); a.emit(0x50)
    a.emit(0xff, 0x52, 0x30)
    # original DrawPrimitive / DrawIndexedPrimitive
    a.emit(0x8b, 0x45, 0xd4); a.emit(0x8b, 0x10)
    if indexed:
        a.emit(0xff, 0x75, 0x1c)            # PrimitiveCount
        a.emit(0xff, 0x75, 0x18)            # StartIndex
        a.emit(0xff, 0x75, 0x14)            # NumVertices
        a.emit(0xff, 0x75, 0x10)            # MinVertexIndex
        a.emit(0xff, 0x75, 0x0c)            # Type
    else:
        a.emit(0xff, 0x75, 0x14)            # PrimitiveCount
        a.emit(0xff, 0x75, 0x10)            # StartVertex
        a.emit(0xff, 0x75, 0x0c)            # Type
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(vt)
    a.emit(0x89, 0x45, 0xd0)                # save result
    # re-lock to restore vertices
    a.emit(0x8b, 0x45, 0xec); a.emit(0x8b, 0x10)
    a.emit(0x6a, 0)
    a.emit(0x8d, 0x4d, 0xe4); a.emit(0x51)
    a.emit(0xff, 0x75, 0xd8)
    a.emit(0xff, 0x75, 0xdc)
    a.emit(0x50)
    a.emit(0xff, 0x52, 0x2c)
    a.emit(0x85, 0xc0); a.jl(lab('dp_done'))
    a.emit(0x8b, 0x7d, 0xe4)
    a.emit(0x8b, 0x4d, 0xe0)
    a.emit(0x8b, 0x5d, 0xe8)
    a.label(lab('dp_unscale'))
    a.emit(0xd9, 0x07)
    a.emit(0xd8, 0x0d); a.imm32(ISX)
    a.emit(0xd9, 0x1f)
    a.emit(0xd9, 0x47, 0x04)
    a.emit(0xd8, 0x0d); a.imm32(ISY)
    a.emit(0xd9, 0x5f, 0x04)
    a.emit(0x01, 0xdf)
    a.emit(0x49)
    a.jne(lab('dp_unscale'))
    a.emit(0x8b, 0x45, 0xec); a.emit(0x8b, 0x10); a.emit(0x50)
    a.emit(0xff, 0x52, 0x30)
    a.label(lab('dp_done'))
    a.emit(0x8b, 0x45, 0xd0); a.jmp(lab('dp_exit'))
    a.label(lab('dp_call_orig'))
    a.emit(0x8b, 0x45, 0xd4); a.emit(0x8b, 0x10)
    if indexed:
        a.emit(0xff, 0x75, 0x1c)
        a.emit(0xff, 0x75, 0x18)
        a.emit(0xff, 0x75, 0x14)
        a.emit(0xff, 0x75, 0x10)
        a.emit(0xff, 0x75, 0x0c)
    else:
        a.emit(0xff, 0x75, 0x14)
        a.emit(0xff, 0x75, 0x10)
        a.emit(0xff, 0x75, 0x0c)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(vt)
    a.label(lab('dp_exit'))
    a.emit(0x8d, 0x65, 0xf4)                # lea esp, [ebp-0xc]
    a.emit(0x5f, 0x5e, 0x5b)                # pop edi, esi, ebx
    a.emit(0x5d)                            # pop ebp
    if indexed:
        a.emit(0xc2, 0x18, 0x00)            # ret 0x18
    else:
        a.emit(0xc2, 0x10, 0x00)            # ret 0x10


def build_draw2d(a):
    _build_draw2d(a, 'draw2d', False)
    _build_draw2d(a, 'draw2di', True)


def build_video(a):
    """Replacement for the Bink preview CopyRects call (device, src, srcRects,
    cRects, dst, dstPoints). Copies the video surface into a texture and draws it
    as a full-screen stretched quad in 800x600 design coordinates, preserving
    render/texture states around the draw."""
    def d8(x):  # ebp + signed disp8
        return x & 0xff
    def push_ebp(off):
        a.emit(0xff, 0x75, d8(off))
    a.label('video_copy')
    a.emit(0x55, 0x8b, 0xec)                # push ebp; mov ebp, esp
    a.emit(0x53, 0x56, 0x57)                # push ebx, esi, edi
    a.emit(0x83, 0xec, 0x60)                # sub esp, 0x60
    # [ebp-0x30..-0x10] D3DSURFACE_DESC, -0x34 surf, -0x38 prevtex, -0x3c dev,
    # -0x40 tmp, -0x44 saved VS handle, -0x48 tmp2
    a.emit(0x8b, 0x45, 0x08, 0x89, 0x45, d8(-0x3c))   # dev = this
    # get source surface desc (size may differ between preview and movies)
    a.emit(0x8b, 0x45, 0x0c, 0x8b, 0x10)    # src; edx = vtable
    a.emit(0x8d, 0x4d, d8(-0x30), 0x51)     # &desc
    a.emit(0x50)
    a.emit(0xff, 0x52, 0x20)                # GetDesc
    a.emit(0x85, 0xc0); a.jl('v_orig')
    # create texture if missing or size changed
    a.emit(0x8b, 0x05); a.imm32(VTEX)
    a.emit(0x85, 0xc0); a.je('v_create')
    a.emit(0x8b, 0x05); a.imm32(VW)
    a.emit(0x3b, 0x45, d8(-0x18)); a.jne('v_create')   # cmp eax,[ebp-0x18]
    a.emit(0x8b, 0x05); a.imm32(VH)
    a.emit(0x3b, 0x45, d8(-0x14)); a.je('v_have_tex')
    a.label('v_create')
    a.emit(0x8b, 0x05); a.imm32(VTEX)
    a.emit(0x85, 0xc0); a.je('v_create2')
    a.emit(0x8b, 0x10, 0x50)
    a.emit(0xff, 0x52, 0x08)                # Release old texture
    a.emit(0xc7, 0x05); a.imm32(VTEX); a.imm32(0)
    a.label('v_create2')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x8d, 0x4d, d8(-0x34), 0x51)     # &tex
    a.emit(0x6a, 0)                         # Pool = DEFAULT
    push_ebp(-0x30)                         # Format
    a.emit(0x6a, 0)                         # Usage
    a.emit(0x6a, 1)                         # Levels
    push_ebp(-0x14)                         # Height
    push_ebp(-0x18)                         # Width
    a.emit(0x50)                            # device
    a.emit(0xff, 0x52, 0x50)                # CreateTexture
    a.emit(0x85, 0xc0); a.jl('v_orig')
    a.emit(0x8b, 0x45, d8(-0x34), 0xa3); a.imm32(VTEX)
    a.emit(0x8b, 0x45, d8(-0x18), 0xa3); a.imm32(VW)
    a.emit(0x8b, 0x45, d8(-0x14), 0xa3); a.imm32(VH)
    a.label('v_have_tex')
    # surf = tex->GetSurfaceLevel(0)
    a.emit(0x8b, 0x05); a.imm32(VTEX)
    a.emit(0x8b, 0x10)                      # edx = vtable
    a.emit(0x8d, 0x4d, d8(-0x34), 0x51)
    a.emit(0x6a, 0); a.emit(0x50)
    a.emit(0xff, 0x52, 0x3c)
    a.emit(0x85, 0xc0); a.jl('v_orig')
    # rect = {0,0,VW,VH} at [ebp-0x60]
    a.emit(0xc7, 0x45, d8(-0x60)); a.imm32(0)
    a.emit(0xc7, 0x45, d8(-0x5c)); a.imm32(0)
    a.emit(0x8b, 0x05); a.imm32(VW); a.emit(0x89, 0x45, d8(-0x58))
    a.emit(0x8b, 0x05); a.imm32(VH); a.emit(0x89, 0x45, d8(-0x54))
    # dev->CopyRects(src, &rect, 1, surf, NULL)
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x6a, 0)
    push_ebp(-0x34)
    a.emit(0x6a, 1)
    a.emit(0x8d, 0x4d, d8(-0x60), 0x51)
    push_ebp(0x0c)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x70)                # CopyRects
    # surf->Release
    a.emit(0x8b, 0x45, d8(-0x34), 0x8b, 0x10, 0x50, 0xff, 0x52, 0x08)
    # save previous texture: GetTexture(0, &prev)
    a.emit(0xc7, 0x45, d8(-0x38)); a.imm32(0)
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x8d, 0x4d, d8(-0x38), 0x51)
    a.emit(0x6a, 0); a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xf0)                # GetTexture
    # save VS handle: GetVertexShader(&h)
    a.emit(0xc7, 0x45, d8(-0x44)); a.imm32(0)
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x8d, 0x4d, d8(-0x44), 0x51)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x134)
    # save render states: table of 11 state ids
    a.emit(0xbe); a.fix.append(('abs32', len(a.b), 'v_rstate')); a.emit(0,0,0,0)
    a.mov_edi_imm(VSAVE_R)
    a.emit(0xbb); a.imm32(11)
    a.label('v_sr_loop')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x57)                            # push edi (pValue)
    a.emit(0xff, 0x36)                      # push [esi] (State)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xcc)                # GetRenderState
    a.emit(0x83, 0xc6, 4, 0x83, 0xc7, 4, 0x4b)
    a.jne('v_sr_loop')
    # save texture stage states: table of 13 (stage,type) pairs
    a.emit(0xbe); a.fix.append(('abs32', len(a.b), 'v_tss_get')); a.emit(0,0,0,0)
    a.mov_edi_imm(VSAVE_T)
    a.emit(0xbb); a.imm32(13)
    a.label('v_st_loop')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x57)                            # pValue
    a.emit(0xff, 0x76, 0x04)                # Type
    a.emit(0xff, 0x36)                      # Stage
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xf8)                # GetTextureStageState
    a.emit(0x83, 0xc6, 8, 0x83, 0xc7, 4, 0x4b)
    a.jne('v_st_loop')
    # set our render states: pairs (state,value), 11
    a.emit(0xbe); a.fix.append(('abs32', len(a.b), 'v_rstate_set')); a.emit(0,0,0,0)
    a.emit(0xbb); a.imm32(11)
    a.label('v_rset_loop')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0xff, 0x76, 0x04)                # Value
    a.emit(0xff, 0x36)                      # State
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xc8)                # SetRenderState
    a.emit(0x83, 0xc6, 8, 0x4b)
    a.jne('v_rset_loop')
    # set our texture stage states: triples (stage,type,value), 13
    a.emit(0xbe); a.fix.append(('abs32', len(a.b), 'v_tss_set')); a.emit(0,0,0,0)
    a.emit(0xbb); a.imm32(13)
    a.label('v_tset_loop')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0xff, 0x76, 0x08)                # Value
    a.emit(0xff, 0x76, 0x04)                # Type
    a.emit(0xff, 0x36)                      # Stage
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xfc)                # SetTextureStageState
    a.emit(0x83, 0xc6, 12, 0x4b)
    a.jne('v_tset_loop')
    # SetTexture(0, tex)
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0xff, 0x35); a.imm32(VTEX)
    a.emit(0x6a, 0); a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xf4)
    # SetVertexShader(0x104)
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x68); a.imm32(0x104)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x130)
    # vertices: always draw the whole video stretched over the full 800x600
    # design screen. The original CopyRects placed the frame at dstPoint (which
    # the movie player centers as (800-VW)/2,(600-VH)/2 and clips to the 800x600
    # backbuffer), so for any video resolution the visible rect is the full screen.
    a.emit(0x8b, 0x75, 0x1c)                # esi = POINT* (kept for compatibility)
    # x0 = 0
    a.emit(0xc7, 0x05); a.imm32(VERT); a.imm32(0)
    a.emit(0xc7, 0x05); a.imm32(VERT + 48); a.imm32(0)
    # x1 = 800 * SX
    a.emit(0xc7, 0x45, d8(-0x40)); a.imm32(800)
    a.emit(0xdb, 0x45, d8(-0x40))
    a.emit(0xd8, 0x0d); a.imm32(SX)
    a.emit(0xd9, 0x1d); a.imm32(VERT + 24)
    a.emit(0xa1); a.imm32(VERT + 24)
    a.emit(0xa3); a.imm32(VERT + 72)
    # y0 = 0
    a.emit(0xc7, 0x05); a.imm32(VERT + 4); a.imm32(0)
    a.emit(0xc7, 0x05); a.imm32(VERT + 28); a.imm32(0)
    # y1 = 600 * SY
    a.emit(0xc7, 0x45, d8(-0x40)); a.imm32(600)
    a.emit(0xdb, 0x45, d8(-0x40))
    a.emit(0xd8, 0x0d); a.imm32(SY)
    a.emit(0xd9, 0x1d); a.imm32(VERT + 52)
    a.emit(0xa1); a.imm32(VERT + 52)
    a.emit(0xa3); a.imm32(VERT + 76)
    # z=0, rhw=1 for all four vertices
    for off in (0, 24, 48, 72):
        a.emit(0xc7, 0x05); a.imm32(VERT + off + 8); a.imm32(0)
        a.emit(0xc7, 0x05); a.imm32(VERT + off + 12); a.imm32(0x3f800000)
    # UVs
    for off, u, v in ((0, 0, 0), (24, 0x3f800000, 0), (48, 0, 0x3f800000),
                      (72, 0x3f800000, 0x3f800000)):
        a.emit(0xc7, 0x05); a.imm32(VERT + off + 16); a.imm32(u)
        a.emit(0xc7, 0x05); a.imm32(VERT + off + 20); a.imm32(v)
    # DrawPrimitiveUP(5, 2, VERT, 24)
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0x6a, 24)
    a.emit(0x68); a.imm32(VERT)
    a.emit(0x6a, 2)
    a.emit(0x6a, 5)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x120)
    # restore previous texture
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    push_ebp(-0x38)
    a.emit(0x6a, 0); a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xf4)
    a.emit(0x8b, 0x45, d8(-0x38), 0x85, 0xc0); a.je('v_norel')
    a.emit(0x8b, 0x10, 0x50)
    a.emit(0xff, 0x52, 0x08)
    a.label('v_norel')
    # restore VS handle
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    push_ebp(-0x44)
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0x130)
    # restore render states
    a.emit(0xbe); a.fix.append(('abs32', len(a.b), 'v_rstate')); a.emit(0,0,0,0)
    a.mov_edi_imm(VSAVE_R)
    a.emit(0xbb); a.imm32(11)
    a.label('v_rres_loop')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0xff, 0x37)                      # Value
    a.emit(0xff, 0x36)                      # State
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xc8)
    a.emit(0x83, 0xc6, 4, 0x83, 0xc7, 4, 0x4b)
    a.jne('v_rres_loop')
    # restore texture stage states
    a.emit(0xbe); a.fix.append(('abs32', len(a.b), 'v_tss_get')); a.emit(0,0,0,0)
    a.mov_edi_imm(VSAVE_T)
    a.emit(0xbb); a.imm32(13)
    a.label('v_tres_loop')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    a.emit(0xff, 0x37)                      # Value
    a.emit(0xff, 0x76, 0x04)                # Type
    a.emit(0xff, 0x36)                      # Stage
    a.emit(0x50)
    a.emit(0xff, 0x92); a.imm32(0xfc)
    a.emit(0x83, 0xc6, 8, 0x83, 0xc7, 4, 0x4b)
    a.jne('v_tres_loop')
    a.emit(0x31, 0xc0)                      # xor eax,eax (S_OK)
    a.jmp('v_exit')
    # fallback: original CopyRects
    a.label('v_orig')
    a.emit(0x8b, 0x45, d8(-0x3c), 0x8b, 0x10)
    push_ebp(0x1c); push_ebp(0x18); push_ebp(0x14); push_ebp(0x10); push_ebp(0x0c)
    a.emit(0x50)
    a.emit(0xff, 0x52, 0x70)
    a.label('v_exit')
    a.emit(0x8d, 0x65, 0xf4)                # lea esp, [ebp-0xc]
    a.emit(0x5f, 0x5e, 0x5b)                # pop edi, esi, ebx
    a.emit(0x5d)                            # pop ebp (caller's frame)
    a.emit(0x83, 0xc4, 0x1c)                # drop return address + 6 args
    a.emit(0x83, 0x3d); a.imm32(VRET); a.emit(0)
    a.jne('v_ret2')
    # emulate clobbered code at 0x4051d9: mov ecx,[ebp-0x1c]; mov edx,[ecx]
    a.emit(0x8b, 0x4d, 0xe4)
    a.emit(0x8b, 0x11)
    a.jmp(0x4051dc)
    a.label('v_ret2')
    # emulate clobbered "test eax,eax" at 0x4253c1, continue at the je
    a.emit(0x85, 0xc0)
    a.emit(0xc7, 0x05); a.imm32(VRET); a.imm32(0)
    a.jmp(0x4253c3)
    # second entry: movie player CopyRects at 0x4253be
    a.label('video_copy2')
    a.emit(0xc7, 0x05); a.imm32(VRET); a.imm32(1)
    a.jmp('video_copy')
    # data tables (dwords)
    a.label('v_rstate')
    for v in (7, 14, 15, 19, 20, 22, 23, 27, 28, 168, 174):
        a.imm32(v)
    a.label('v_tss_get')
    for st, ty in ((0, 1), (0, 2), (0, 3), (0, 4), (0, 5), (0, 6),
                   (0, 13), (0, 14), (0, 17), (0, 18), (0, 19),
                   (1, 1), (1, 4)):
        a.imm32(st); a.imm32(ty)
    a.label('v_rstate_set')
    for st, val in ((7, 0), (14, 0), (15, 0), (19, 5), (20, 6), (22, 3),
                    (23, 4), (27, 0), (28, 0), (168, 15), (174, 0)):
        a.imm32(st); a.imm32(val)
    a.label('v_tss_set')
    for st, ty, val in ((0, 1, 2), (0, 2, 2), (0, 3, 0), (0, 4, 2), (0, 5, 2),
                        (0, 6, 0), (0, 13, 1), (0, 14, 1), (0, 17, 2),
                        (0, 18, 2), (0, 19, 2), (1, 1, 1), (1, 4, 1)):
        a.imm32(st); a.imm32(ty); a.imm32(val)


# ---------------------------------------------------------------- options ctor: extra rows
def build_init(a):
    a.label('cave_init')
    def load(key, dst):
        a.push(dst); a.push(key); a.mov_ecx_mem(0x494d50); a.call(0x418840)
    def meas(src, ext):
        a.push(ext); a.push(src); a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x4168d0)
    load(S_OPT7, D_LABEL); meas(D_LABEL, D_LEXT)
    load(S_OPT7V, D_ACTION); meas(D_ACTION, D_AEXT)
    load(S_OPT5, D_L6); meas(D_L6, D_L5EXT)
    load(S_OPT6, D_L7); meas(D_L7, D_L6EXT)
    load(S_OPT8, D_L8); meas(D_L8, SM_EXT + 0)
    load(S_OPT9, D_L9); meas(D_L9, SM_EXT + 8)
    # display mode list + saved cfg (resolution, window mode, slider settings)
    a.call('load_cfg')
    # measure mode strings
    a.emit(0x31, 0xf6)
    a.label('init_mode_loop')
    a.emit(0x60)
    a.emit(0x89, 0xf0); a.emit(0xc1, 0xe0, 0x03)
    a.emit(0x05); a.imm32(MODE_EXT); a.emit(0x50)
    a.emit(0x8b, 0x04, 0xb5); a.imm32(MODE_TBL); a.emit(0x50)
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x4168d0)
    a.emit(0x61)
    a.emit(0x46)
    a.emit(0x83, 0xfe, 2)
    a.jl('init_mode_loop')
    # measure "WxH" strings of all available display modes
    a.emit(0x31, 0xf6)                      # xor esi, esi
    a.label('init_res_loop')
    a.emit(0x89, 0xf0)                      # mov eax, esi
    a.call('format_res')                    # TMPSTR = "WxH" (preserves esi,edi)
    a.emit(0x60)                            # pushad
    a.emit(0x89, 0xf0)                      # mov eax, esi
    a.emit(0xc1, 0xe0, 0x03)                # shl eax, 3
    a.emit(0x05); a.imm32(MEXT)             # add eax, MEXT
    a.emit(0x50)                            # push eax (out extent)
    a.push(TMPSTR)                          # push str
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x4168d0)
    a.emit(0x61)                            # popad
    a.emit(0x46)                            # inc esi
    a.emit(0x3b, 0x35); a.imm32(MODE_CNT)   # cmp esi, [MODE_CNT]
    a.jb('init_res_loop')
    # fresh overlay state
    a.mov_mem_imm32(LIST_OPEN, 0)
    a.mov_mem_imm32(LIST_TOP, 0)
    a.mov_mem_imm32(LIST_HOVER, 0)
    a.mov_mem_imm32(SWALLOW, 0)
    a.mov_mem_imm32(DRAG, 0)
    a.call('apply_cursor_scale')
    a.jmp(0x4335cd)


def build_resolve(a):
    a.label('resolve_api')
    a.emit(0x60)                            # pushad
    a.push(S_USER32); a.call_mem(0x4860c4)  # LoadLibraryA
    a.emit(0x89, 0xc6)                      # mov esi, eax
    a.push(S_SWL); a.emit(0x56); a.call_mem(0x4860c8)   # GetProcAddress
    a.mov_mem_eax(SWL_PTR)
    a.push(S_AWRE); a.emit(0x56); a.call_mem(0x4860c8)
    a.mov_mem_eax(AWRE_PTR)
    a.push(S_EDS); a.emit(0x56); a.call_mem(0x4860c8)
    a.mov_mem_eax(EDS_PTR)
    a.emit(0x61)                            # popad
    a.emit(0xc3)                            # ret


# ---------------------------------------------------------------- options draw
def build_draw(a):
    a.label('cave_draw')
    a.emit(0x0f, 0xbf, 0x4d, 0xf0)      # movsx ecx, word [ebp-0x10] (i)
    a.emit(0x8b, 0x55, 0xe4)            # mov edx, [ebp-0x1c] (obj)
    a.emit(0x6b, 0xc1, ROW_STEP)        # imul eax, ecx, ROW_STEP
    a.emit(0x05); a.imm32(ROW_BASE)     # add eax, ROW_BASE
    a.emit(0x83, 0xf9, 3)               # cmp ecx, 3
    a.jl('cd_gap_done')
    a.emit(0x05); a.imm32(ROW_GAP3)     # add eax, ROW_GAP3
    a.emit(0x83, 0xf9, 4)               # cmp ecx, 4
    a.jl('cd_gap_done')
    a.emit(0x05); a.imm32(ROW_GAP4)     # add eax, ROW_GAP4
    a.label('cd_gap_done')
    a.emit(0x66, 0x89, 0x45, 0xec)      # mov [ebp-0x14], ax (rowY)
    a.emit(0x83, 0xf9, ROW_CHAPTER)     # cmp ecx, ROW_CHAPTER
    a.je('draw_chapter')
    a.emit(0x83, 0xf9, ROW_SLIDER0)     # cmp ecx, ROW_SLIDER0
    a.jge('draw_slider')
    a.emit(0x83, 0xf9, ROW_RES)         # cmp ecx, 4
    a.jge('draw_dyn')
    a.jmp(0x432b46)                     # native rows 0..3
    # ---- row 8: chapter select (last item before "Готово")
    a.label('draw_chapter')
    a.mov_eax_mem(D_LEXT)
    a.emit(0x89, 0xc1)                  # mov ecx, eax
    a.emit(0xd1, 0xf9)                  # sar ecx, 1
    a.emit(0x31, 0xd2, 0xb2, 0xc8)      # xor edx,edx; mov dl,200
    a.emit(0x2b, 0xd1)                  # sub edx, ecx
    a.emit(0x89, 0x55, 0x90)            # mov [ebp-0x70], edx
    a.emit(0x0f, 0xbf, 0x45, 0xec)      # movsx eax, word [ebp-0x14]
    a.emit(0x89, 0x45, 0x8c)            # mov [ebp-0x74], eax
    a.push(1); a.push(D_LABEL); a.push(-1)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x8c); a.emit(0xd9, 0x1c, 0x24)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x90); a.emit(0xd9, 0x1c, 0x24)
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x416780)
    # action centered at 525
    a.mov_eax_mem(D_AEXT)
    a.emit(0x89, 0xc1); a.emit(0xd1, 0xf9)
    a.mov_edx_imm(525)
    a.emit(0x2b, 0xd1); a.emit(0x89, 0x55, 0x90)
    a.emit(0x8b, 0x55, 0xe4)            # mov edx, [ebp-0x1c]
    a.emit(0x0f, 0xbf, 0x82, 0xda, 0x02, 0, 0)  # movsx eax, word [edx+0x2da]
    a.emit(0x83, 0xf8, 2 * ROW_CHAPTER + 1)   # cmp eax, 13 (chapter action id)
    a.emit(0xb8, 0xff, 0xff, 0xff, 0xff)
    a.jne('draw_no_hover')
    a.emit(0xb8, 0x82, 0xff, 0xf5, 0xff)
    a.label('draw_no_hover')
    a.push(1); a.push(D_ACTION); a.emit(0x50)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x8c); a.emit(0xd9, 0x1c, 0x24)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x90); a.emit(0xd9, 0x1c, 0x24)
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x416780)
    a.call('draw_list')                 # resolution popup on top of all rows
    a.jmp(0x432b26)
    # ---- rows 4, 5: label + dynamic value (resolution, scaling type)
    a.label('draw_dyn')
    a.emit(0x89, 0xce)                  # mov esi, ecx (i)
    a.mov_eax_imm(D_L6); a.mov_edi_imm(D_L5EXT)
    a.emit(0x83, 0xfe, ROW_RES)         # cmp esi, 4
    a.je('dd_lbl')
    a.mov_eax_imm(D_L7); a.mov_edi_imm(D_L6EXT)
    a.label('dd_lbl')
    a.emit(0x50)                        # push eax (label ptr)
    a.emit(0x8b, 0x0f)                  # mov ecx, [edi] (label width)
    a.emit(0xd1, 0xf9)                  # sar ecx, 1
    a.mov_edx_imm(200)
    a.emit(0x2b, 0xd1)                  # sub edx, ecx
    a.emit(0x89, 0x55, 0x90)            # mov [ebp-0x70], edx
    a.emit(0x0f, 0xbf, 0x45, 0xec)      # movsx eax, word [ebp-0x14]
    a.emit(0x89, 0x45, 0x8c)            # mov [ebp-0x74], eax
    a.emit(0x58)                        # pop eax (label ptr)
    a.push(1); a.emit(0x50); a.push(-1)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x8c); a.emit(0xd9, 0x1c, 0x24)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x90); a.emit(0xd9, 0x1c, 0x24)
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x416780)
    # value string + width
    a.emit(0x83, 0xfe, ROW_RES)
    a.jne('dd_mode')
    a.mov_eax_mem(CUR_RES)
    a.call('format_res')                # TMPSTR = "WxH", eax = index
    a.emit(0x8b, 0x0c, 0xc5); a.imm32(MEXT)      # mov ecx, [eax*8+MEXT] (width)
    a.mov_edi_imm(TMPSTR)
    a.jmp('dd_have')
    a.label('dd_mode')
    a.mov_eax_mem(CUR_MODE)
    a.emit(0x8b, 0x3c, 0x85); a.imm32(MODE_TBL)
    a.emit(0x8b, 0x0c, 0xc5); a.imm32(MODE_EXT)
    a.label('dd_have')
    a.emit(0xd1, 0xf9)                  # sar ecx, 1
    a.mov_edx_imm(525)
    a.emit(0x2b, 0xd1)                  # sub edx, ecx
    a.emit(0x89, 0x55, 0x90)            # mov [ebp-0x70], edx
    a.emit(0x8b, 0x55, 0xe4)            # mov edx, [ebp-0x1c]
    a.emit(0x0f, 0xbf, 0x82, 0xda, 0x02, 0, 0)
    a.emit(0x8d, 0x4c, 0x36, 0x01)      # lea ecx, [esi+esi+1] (hover id = 2*i+1)
    a.emit(0x39, 0xc8)                  # cmp eax, ecx
    a.emit(0xb8, 0xff, 0xff, 0xff, 0xff)
    a.jne('dd_nohover')
    a.emit(0xb8, 0x82, 0xff, 0xf5, 0xff)
    a.label('dd_nohover')
    a.push(1); a.emit(0x57); a.emit(0x50)   # push 1; push edi; push eax
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x8c); a.emit(0xd9, 0x1c, 0x24)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x90); a.emit(0xd9, 0x1c, 0x24)
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x416780)
    a.jmp(0x432b26)
    # ---- rows 6..7: sliders (label, native rope + knob cutouts, value %)
    def imm_lbl(v):
        a.fix.append(('abs32', len(a.b), v)); a.emit(0, 0, 0, 0)
    a.label('draw_slider')
    a.emit(0x89, 0xce)                      # mov esi, ecx (row i)
    a.emit(0x83, 0xee, ROW_SLIDER0)         # sub esi, ROW_SLIDER0 (k)
    # label ptr = D_L8 + k*0x40
    a.emit(0x89, 0xf0); a.emit(0xc1, 0xe0, 6)
    a.emit(0x05); a.imm32(D_L8); a.emit(0x50)
    # ext ptr -> edi = SM_EXT + k*8
    a.emit(0x89, 0xf7); a.emit(0xc1, 0xe7, 3)
    a.emit(0x81, 0xc7); a.imm32(SM_EXT)
    # label centered at x=200, y=rowY
    a.emit(0x8b, 0x0f); a.emit(0xd1, 0xf9)  # ecx = width/2
    a.mov_edx_imm(200); a.emit(0x2b, 0xd1)
    a.emit(0x89, 0x55, 0x90)                # [ebp-0x70] = x
    a.emit(0x0f, 0xbf, 0x45, 0xec); a.emit(0x89, 0x45, 0x8c)
    a.emit(0x58)                            # eax = label ptr
    a.push(1); a.emit(0x50); a.push(-1)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x8c); a.emit(0xd9, 0x1c, 0x24)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x90); a.emit(0xd9, 0x1c, 0x24)
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x416780)
    # idx = (val - min) / step -> DTMP+4
    a.emit(0x8b, 0x04, 0xb5); a.imm32(SET_BASE)
    a.emit(0x2b, 0x04, 0xb5); imm_lbl('tbl_min')
    a.emit(0x31, 0xd2)                      # xor edx, edx
    a.emit(0x8b, 0x0c, 0xb5); imm_lbl('tbl_step')
    a.emit(0xf7, 0xf1)                      # eax = idx
    a.mov_mem_eax(DTMP + 4)
    # hover flag = (obj->hover == 2*i+1) -> DTMP+8
    a.emit(0x8b, 0x4d, 0xe4)                # mov ecx, [ebp-0x1c] (obj)
    a.emit(0x0f, 0xbf, 0x81, 0xda, 0x02, 0, 0)
    a.emit(0x8d, 0x4c, 0x36, 2 * ROW_SLIDER0 + 1)
    a.emit(0x39, 0xc8)                      # cmp eax, ecx
    a.emit(0x0f, 0x94, 0xc0)                # sete al
    a.emit(0x0f, 0xb6, 0xc0)                # movzx eax, al
    a.mov_mem_eax(DTMP + 8)
    # ---- rope cutout: obj+0xc38 (sliderbar.tga), centered at x=600, y=rowY+5
    a.emit(0x8b, 0x55, 0xe4)                # edx = obj
    a.emit(0x8b, 0x82, 0x38, 0x0c, 0, 0)    # eax = [obj+0xc38] rope sprite
    a.emit(0x85, 0xc0)
    a.je('ds_knob')
    a.emit(0x8b, 0xc8)                      # mov ecx, eax (sprite = this)
    a.emit(0x0f, 0xbf, 0x80, 0xcc, 0x05, 0, 0)   # movsx eax, word [eax+0x5cc] (width)
    a.emit(0x99)                            # cdq
    a.emit(0x2b, 0xc2)                      # sub eax, edx
    a.emit(0xd1, 0xf8)                      # sar eax, 1
    a.mov_edx_imm(SL_ROPE_CX)
    a.emit(0x29, 0xc2)                      # sub edx, eax -> ropeX
    a.emit(0x89, 0x15); a.imm32(DTMP)       # [DTMP] = ropeX
    a.emit(0x52)                            # push edx
    a.emit(0xdb, 0x04, 0x24)                # fild dword [esp]
    a.emit(0x83, 0xc4, 4)                   # add esp, 4
    a.emit(0xd9, 0x59, 0x10)                # fstp dword [ecx+0x10] (x)
    a.emit(0x0f, 0xbf, 0x55, 0xec)          # movsx edx, word [ebp-0x14] (rowY)
    a.emit(0x83, 0xc2, 5)                   # add edx, 5
    a.emit(0x52)
    a.emit(0xdb, 0x04, 0x24)
    a.emit(0x83, 0xc4, 4)
    a.emit(0xd9, 0x59, 0x14)                # fstp dword [ecx+0x14] (y)
    a.emit(0x8b, 0x11)                      # mov edx, [ecx]
    a.emit(0xff, 0x52, 0x08)                # call [edx+8] (draw)
    # ---- knob cutout: obj+0xc3c (slider.tga), x = ropeX + 32 + idx*240/N, y = rowY-5
    a.label('ds_knob')
    a.emit(0x8b, 0x55, 0xe4)                # edx = obj
    a.emit(0x8b, 0x82, 0x3c, 0x0c, 0, 0)    # eax = [obj+0xc3c] knob sprite
    a.emit(0x85, 0xc0)
    a.je('ds_val')
    a.mov_eax_mem(DTMP + 4)                       # eax = idx (current row)
    a.emit(0x69, 0xc0); a.imm32(SL_KNOB_TRAVEL)   # imul eax, travel
    a.emit(0x8b, 0x0c, 0xb5); imm_lbl('tbl_n')    # ecx = N
    a.emit(0x89, 0xca)                            # edx = N
    a.emit(0xd1, 0xea)                            # shr edx, 1
    a.emit(0x01, 0xd0)                            # add eax, edx (round)
    a.emit(0x31, 0xd2)                            # xor edx, edx
    a.emit(0xf7, 0xf1)                            # div ecx -> offset
    a.emit(0x03, 0x05); a.imm32(DTMP)             # add eax, [DTMP] (ropeX)
    a.emit(0x05); a.imm32(SL_KNOB_X0)             # add eax, 32
    a.emit(0x89, 0xc2)                      # mov edx, eax (knobX)
    a.emit(0x52)                            # push edx
    a.emit(0xdb, 0x04, 0x24)                # fild dword [esp]
    a.emit(0x83, 0xc4, 4)
    a.emit(0x8b, 0x45, 0xe4)                # obj
    a.emit(0x8b, 0x80, 0x3c, 0x0c, 0, 0)    # eax = knob sprite
    a.emit(0xd9, 0x58, 0x10)                # fstp dword [eax+0x10] (x)
    a.emit(0x0f, 0xbf, 0x55, 0xec)          # movsx edx, word [ebp-0x14] (rowY)
    a.emit(0x83, 0xea, 5)                   # sub edx, 5
    a.emit(0x52)
    a.emit(0xdb, 0x04, 0x24)
    a.emit(0x83, 0xc4, 4)
    a.emit(0xd9, 0x58, 0x14)                # fstp dword [eax+0x14] (y)
    a.emit(0x8b, 0xc8)                      # mov ecx, eax (this)
    a.emit(0x8b, 0x11)                      # mov edx, [ecx]
    a.emit(0xff, 0x52, 0x08)                # call [edx+8] (draw)
    # value text: "NNN%" right-aligned at SL_VALX
    a.label('ds_val')
    a.mov_edi_imm(VAL_TMP)
    a.emit(0x8b, 0x04, 0xb5); a.imm32(SET_BASE)
    a.call('putint')
    a.emit(0xc6, 0x07, ord('%'), 0x47, 0xc6, 0x07, 0)
    a.push(VAL_EXT); a.push(VAL_TMP); a.push(2)
    a.mov_ecx_mem(0x494d50); a.call(0x4168d0)
    a.mov_eax_mem(VAL_EXT)
    a.emit(0x89, 0xc1)                      # mov ecx, eax
    a.mov_eax_imm(SL_VALX)
    a.emit(0x29, 0xc8)                      # sub eax, ecx
    a.emit(0x89, 0x45, 0x90)                # [ebp-0x70] = x
    a.emit(0x0f, 0xbf, 0x45, 0xec); a.emit(0x89, 0x45, 0x8c)
    a.mov_eax_mem(DTMP + 8)
    a.emit(0x85, 0xc0)
    a.mov_eax_imm(0xffffffff)
    a.je('ds_vc')
    a.mov_eax_imm(0xfff5ff82)
    a.label('ds_vc')
    a.push(1); a.push(VAL_TMP); a.emit(0x50)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x8c); a.emit(0xd9, 0x1c, 0x24)
    a.emit(0x83, 0xec, 4); a.emit(0xdb, 0x45, 0x90); a.emit(0xd9, 0x1c, 0x24)
    a.push(2); a.mov_ecx_mem(0x494d50); a.call(0x416780)
    a.jmp(0x432b26)


# ---------------------------------------------------------------- options hit test
def build_hit(a):
    a.label('cave_hit')
    a.emit(0x0f, 0xbf, 0x4d, 0xf0)      # movsx ecx, word [ebp-0x10] (i)
    a.emit(0x8b, 0x55, 0xe8)            # mov edx, [ebp-0x18] (obj)
    a.emit(0x6b, 0xc1, ROW_STEP)
    a.emit(0x05); a.imm32(ROW_BASE)
    a.emit(0x83, 0xf9, 3)               # cmp ecx, 3
    a.jl('ch_gap_done')
    a.emit(0x05); a.imm32(ROW_GAP3)     # add eax, ROW_GAP3
    a.emit(0x83, 0xf9, 4)               # cmp ecx, 4
    a.jl('ch_gap_done')
    a.emit(0x05); a.imm32(ROW_GAP4)     # add eax, ROW_GAP4
    a.label('ch_gap_done')
    a.emit(0x66, 0x89, 0x45, 0xec)      # mov [ebp-0x14], ax
    a.emit(0x83, 0xf9, ROW_CHAPTER)     # cmp ecx, ROW_CHAPTER
    a.je('hit_chapter')
    a.emit(0x83, 0xf9, ROW_SLIDER0)     # cmp ecx, ROW_SLIDER0
    a.jge('hit_slider')
    a.emit(0x83, 0xf9, ROW_RES)         # cmp ecx, 4
    a.jge('hit_dyn')
    a.jmp(0x434e31)                     # native rows 0..3
    # ---- rows 6..7: slider rows -> id 2*i+1
    a.label('hit_slider')
    a.emit(0x0f, 0xbf, 0x4d, 0x0c)      # movsx ecx, word [ebp+0xc] (my)
    a.emit(0x0f, 0xbf, 0x55, 0xec)      # movsx edx, word [ebp-0x14] (rowY)
    a.emit(0x3b, 0xca)                  # cmp ecx, edx
    a.jl('hit_next')
    a.emit(0x0f, 0xbf, 0x45, 0xf0)      # movsx eax, word [ebp-0x10] (i)
    a.emit(0x83, 0xe8, ROW_SLIDER0)     # sub eax, ROW_SLIDER0 (k)
    a.emit(0x8b, 0x04, 0xc5); a.imm32(SM_EXT + 4)   # height = [k*8+SM_EXT+4]
    a.emit(0x03, 0xd0)                  # add edx, eax
    a.emit(0x3b, 0xca)                  # cmp ecx, edx
    a.jg('hit_next')
    a.emit(0x0f, 0xbf, 0x45, 0xf0)      # eax = i
    a.emit(0x8d, 0x44, 0x00, 1)         # lea eax, [eax+eax+1]
    a.jmp(0x4350ae)
    # ---- chapter row -> id 2*ROW_CHAPTER+1
    a.label('hit_chapter')
    a.emit(0x0f, 0xbf, 0x4d, 0x0c)      # movsx ecx, word [ebp+0xc] (my)
    a.emit(0x0f, 0xbf, 0x55, 0xec)      # movsx edx, word [ebp-0x14] (rowY)
    a.emit(0x3b, 0xca)                  # cmp ecx, edx
    a.jl('hit_next')
    a.mov_eax_mem(D_LEXT + 4)
    a.emit(0x03, 0xd0)                  # add edx, eax
    a.emit(0x3b, 0xca)                  # cmp ecx, edx
    a.jle('hit_yes9')
    a.jmp('hit_next')
    a.label('hit_yes9')
    a.emit(0x6a, 2 * ROW_CHAPTER + 1, 0x58)   # push 13; pop eax
    a.jmp(0x4350ae)
    # ---- rows 4, 5 -> ids 9, 11
    a.label('hit_dyn')
    a.emit(0x89, 0xce)                  # mov esi, ecx (i)
    a.emit(0x0f, 0xbf, 0x4d, 0x0c)
    a.emit(0x0f, 0xbf, 0x55, 0xec)
    a.emit(0x3b, 0xca)
    a.jl('hit_next')
    a.mov_eax_mem(D_L5EXT + 4)
    a.emit(0x83, 0xfe, ROW_RES)
    a.je('hd_len')
    a.mov_eax_mem(D_L6EXT + 4)
    a.label('hd_len')
    a.emit(0x03, 0xd0)                  # add edx, eax
    a.emit(0x3b, 0xca)
    a.jg('hit_next')
    a.emit(0x8d, 0x44, 0x36, 0x01)      # lea eax, [esi+esi+1] (id = 2*i+1)
    a.jmp(0x4350ae)
    a.label('hit_next')
    a.jmp(0x434e11)


# ---------------------------------------------------------------- options action
def build_action(a):
    a.label('cave_action')
    a.emit(0x0f, 0xbf, 0x45, 0x08)      # movsx eax, word [ebp+8]
    a.emit(0x85, 0xc0)                  # test eax, eax
    a.je('act_close')
    a.emit(0x83, 0xf8, 2 * ROW_RES + 1)       # id 9
    a.je('act_res')
    a.emit(0x83, 0xf8, 2 * ROW_MODE + 1)      # id 11
    a.je('act_mode')
    a.emit(0x83, 0xf8, 2 * ROW_SLIDER0 + 1)   # id 13
    a.jb(0x43528c)                      # native rows 0..3 (ids 1..8)
    a.emit(0x3d); a.imm32(2 * (ROW_SLIDER0 + 1) + 1)   # id 15 (last slider)
    a.ja('act_chk_chapter')
    a.jmp('act_slider')
    a.label('act_chk_chapter')
    a.emit(0x83, 0xf8, 2 * ROW_CHAPTER + 1)   # id 17
    a.je('act_chapter')
    a.jmp(0x43528c)                     # native rows 0..3
    a.label('act_close')
    a.mov_mem_imm32(LIST_OPEN, 0)
    a.jmp(0x43527f)                     # native "Готово": close options
    # ---- row 8: chapter select
    a.label('act_chapter')
    a.mov_mem_imm32(LIST_OPEN, 0)
    a.emit(0x8b, 0x4d, 0xfc); a.call(0x433010)   # close options
    a.emit(0x8b, 0x4d, 0xfc); a.call(0x431590)   # reset pause state
    a.mov_ecx_mem(0x494d48); a.call(0x4122e0)    # reset game world
    a.mov_eax_mem(0x494d50)
    a.emit(0xc7, 0x40, 0x44, 0, 0, 0, 0)         # mov dword [eax+0x44], 0
    a.mov_ecx_mem(0x494d44); a.call(0x407c00)    # clear command queue
    def enqueue(name, arg1):
        a.push(0); a.push(0); a.push(0); a.push(arg1); a.push(name)
        a.mov_ecx_mem(0x494d44); a.call(0x4077f0)
    enqueue(0x48d394, 0x48d588)         # fade out
    enqueue(0x48d3a4, 0x48d818)         # location menus
    enqueue(0x48d39c, S_TITLE02)        # scene Title02
    enqueue(0x48d394, 0x48d5dc)         # fade in
    a.jmp(0x43535f)
    # ---- row 4: open the list of all available display modes
    a.label('act_res')
    a.mov_mem_imm32(LIST_OPEN, 1)
    a.mov_eax_mem(CUR_RES)
    a.mov_mem_eax(LIST_HOVER)
    a.emit(0x2d); a.imm32(NVIS // 2)    # sub eax, NVIS/2
    a.jns('ar_top_ok')
    a.emit(0x31, 0xc0)                  # xor eax, eax
    a.label('ar_top_ok')
    a.mov_edx_mem(MODE_CNT)
    a.emit(0x83, 0xea, NVIS)            # sub edx, NVIS
    a.jns('ar_max_ok')
    a.emit(0x31, 0xd2)                  # xor edx, edx
    a.label('ar_max_ok')
    a.emit(0x39, 0xd0)                  # cmp eax, edx
    a.jle('ar_clamp_ok')
    a.emit(0x89, 0xd0)                  # mov eax, edx
    a.label('ar_clamp_ok')
    a.mov_mem_eax(LIST_TOP)
    a.jmp(0x43535f)
    # ---- row 5: toggle scaling type
    a.label('act_mode')
    a.mov_eax_mem(CUR_MODE)
    a.emit(0x83, 0xf0, 1)               # xor eax, 1
    a.mov_mem_eax(CUR_MODE)
    a.call('write_cfg')
    a.call('apply_window')
    a.jmp(0x43535f)
    # ---- rows 6..7: slider clicked -> value from cursor x, start dragging
    a.label('act_slider')
    a.emit(0x0f, 0xbf, 0x45, 0x08)      # eax = id
    a.emit(0x48)                        # dec eax
    a.emit(0xd1, 0xf8)                  # sar eax, 1
    a.emit(0x2d); a.imm32(ROW_SLIDER0)  # sub eax, ROW_SLIDER0 (k)
    a.emit(0x50)                        # push k
    a.emit(0x40)                        # inc eax
    a.mov_mem_eax(DRAG)
    a.emit(0xd9, 0x05); a.imm32(0x48dfdc)   # fld dword [mouse X]
    a.call(0x479f94)                    # eax = int(mouse X)
    a.emit(0x59)                        # pop ecx (k)
    a.emit(0x89, 0xc2)                  # mov edx, eax
    a.call('slider_set_x')
    a.call('write_cfg')
    a.jmp(0x43535f)


# ---------------------------------------------------------------- apply resolution + window mode
def build_apply(a):
    a.label('apply_window')
    a.emit(0x60)                        # pushad
    a.emit(0x55)                        # push ebp
    a.emit(0x89, 0xe5)                  # mov ebp, esp
    a.emit(0x83, 0xec, 48)              # sub esp, 48
    a.mov_eax_mem(CUR_RES)
    a.emit(0x8b, 0x0c, 0x85); a.imm32(MODE_W)
    a.emit(0x89, 0x4d, 0xfc)            # [ebp-4] = W (windowed client size)
    a.emit(0x8b, 0x0c, 0x85); a.imm32(MODE_H)
    a.emit(0x89, 0x4d, 0xf8)            # [ebp-8] = H
    a.mov_eax_mem(CUR_MODE)
    a.emit(0x89, 0x45, 0xf4)            # [ebp-12] = mode
    a.mov_ebx_mem(0x494fe0)             # ebx = hwnd
    a.mov_esi_mem(SWL_PTR)              # esi = SetWindowLongA
    a.mov_edi_mem(AWRE_PTR)             # edi = AdjustWindowRectEx
    a.emit(0x85, 0xc0)                  # test eax, eax
    a.jne('aw_windowed')
    # ---- borderless fullscreen: WS_POPUP|WS_VISIBLE over the whole primary monitor,
    #      WS_EX_APPWINDOW, not topmost -> other apps can be opened on top, game stays
    a.push(0x90000000); a.push(-16); a.emit(0x53); a.emit(0xff, 0xd6)
    a.push(0x00040000); a.push(-20); a.emit(0x53); a.emit(0xff, 0xd6)
    a.push(0); a.call_mem(0x48619c)     # GetSystemMetrics(SM_CXSCREEN)
    a.emit(0x89, 0x45, 0xfc)            # W = screen width
    a.push(1); a.call_mem(0x48619c)     # GetSystemMetrics(SM_CYSCREEN)
    a.emit(0x89, 0x45, 0xf8)            # H = screen height
    a.emit(0x31, 0xc0)                  # xor eax, eax
    a.emit(0x89, 0x45, 0xf0)            # x = 0
    a.emit(0x89, 0x45, 0xec)            # y = 0
    a.push(0x60)                        # SWP_FRAMECHANGED|SWP_NOACTIVATE|SWP_NOZORDER
    a.emit(0xff, 0x75, 0xf8)            # H
    a.emit(0xff, 0x75, 0xfc)            # W
    a.push(0)                           # y
    a.push(0)                           # x
    a.push(0)
    a.emit(0x53)                        # hwnd
    a.call_mem(0x4861dc)                # SetWindowPos
    a.jmp('aw_done')
    # ---- windowed: caption + thick frame, client W x H, centered
    a.label('aw_windowed')
    a.push(0x10CF0000); a.push(-16); a.emit(0x53); a.emit(0xff, 0xd6)
    a.push(0x100); a.push(-20); a.emit(0x53); a.emit(0xff, 0xd6)
    a.emit(0x31, 0xc0)                  # xor eax, eax
    a.emit(0x89, 0x45, 0xdc)            # rect.left = 0
    a.emit(0x89, 0x45, 0xe0)            # rect.top = 0
    a.emit(0x8b, 0x45, 0xfc); a.emit(0x89, 0x45, 0xe4)   # rect.right = W
    a.emit(0x8b, 0x45, 0xf8); a.emit(0x89, 0x45, 0xe8)   # rect.bottom = H
    a.push(0x100); a.push(0); a.push(0x00CF0000)
    a.emit(0x8d, 0x45, 0xdc); a.emit(0x50)               # push &rect
    a.emit(0xff, 0xd7)                  # AdjustWindowRectEx
    a.emit(0x8b, 0x45, 0xe4); a.emit(0x2b, 0x45, 0xdc); a.emit(0x89, 0x45, 0xfc)  # outerW
    a.emit(0x8b, 0x45, 0xe8); a.emit(0x2b, 0x45, 0xe0); a.emit(0x89, 0x45, 0xf8)  # outerH
    a.push(0); a.call_mem(0x48619c)
    a.emit(0x2b, 0x45, 0xfc); a.emit(0xd1, 0xf8); a.emit(0x79, 2); a.emit(0x31, 0xc0); a.emit(0x89, 0x45, 0xf0)  # x
    a.push(1); a.call_mem(0x48619c)
    a.emit(0x2b, 0x45, 0xf8); a.emit(0xd1, 0xf8); a.emit(0x79, 2); a.emit(0x31, 0xc0); a.emit(0x89, 0x45, 0xec)  # y
    a.push(0x60)
    a.emit(0xff, 0x75, 0xf8)
    a.emit(0xff, 0x75, 0xfc)
    a.emit(0xff, 0x75, 0xec)
    a.emit(0xff, 0x75, 0xf0)
    a.push(0)
    a.emit(0x53)
    a.call_mem(0x4861dc)
    a.label('aw_done')
    a.emit(0x89, 0xec)                  # mov esp, ebp
    a.emit(0x5d)                        # pop ebp
    a.emit(0x61)                        # popad
    a.emit(0xc3)                        # ret


# ---------------------------------------------------------------- startup hook: apply saved cfg on launch
def build_start(a):
    a.label('start_hook')
    a.emit(0x89, 0x0d); a.imm32(0x494fe0)   # mov [0x494fe0], ecx (hwnd just created)
    a.emit(0x60)                            # pushad
    a.mov_mem_imm32(PENDING, 3)
    a.call('load_cfg')
    a.call('apply_window')
    a.emit(0x61)                            # popad
    a.jmp(0x436ce5)


def build_frame(a):
    a.label('frame_hook')
    a.emit(0x60)                            # pushad
    a.mov_eax_mem(PENDING)
    a.emit(0x85, 0xc0)                      # test eax, eax
    a.je('fh_done')
    a.emit(0x48)                            # dec eax
    a.mov_mem_eax(PENDING)
    a.call('apply_window')
    a.label('fh_done')
    a.emit(0x61)                            # popad
    a.emit(0x83, 0x3d); a.imm32(0x48dfd8); a.emit(0x00)   # cmp dword [0x48dfd8], 0
    a.jmp(0x436d86)


# ---------------------------------------------------------------- cfg file read/parse/write
def build_loadcfg(a):
    a.label('load_cfg')
    a.call('resolve_api')
    a.call('enum_modes')
    a.emit(0x60)                        # pushad
    # CFG_PATH = <dir of exe>\sb4hd.cfg
    a.push(260); a.push(CFG_PATH); a.push(0); a.call_mem(0x486170)   # GetModuleFileNameA
    a.mov_edi_imm(CFG_PATH)
    a.emit(0x31, 0xc0)                  # xor eax, eax
    a.mov_ecx_imm(260)
    a.emit(0xf2, 0xae)                  # repne scasb
    a.label('lc_back')
    a.emit(0x4f)                        # dec edi
    a.emit(0x80, 0x3f, 0x5c)            # cmp byte [edi], '\'
    a.jne('lc_back')
    a.emit(0x47)                        # inc edi
    a.mov_esi_imm(CFGNAME)
    a.mov_ecx_imm(len('sb4hd.cfg') + 1)
    a.emit(0xf3, 0xa4)                  # rep movsb
    # defaults: windowed 800x600 (800x600 is always present in the list), sliders at 100%
    a.mov_mem_imm32(CUR_MODE, DEFAULT_MODE)
    a.mov_mem_imm32(SET_MS, 100)
    a.mov_mem_imm32(SET_CS, 100)
    a.mov_mem_imm32(SET_LF, 0)
    a.push(DEFAULT_RES[1]); a.push(DEFAULT_RES[0]); a.call('find_or_add')
    a.mov_mem_eax(CUR_RES)
    # zero CFG_BUF (32 bytes)
    a.emit(0x31, 0xc0)                  # xor eax, eax
    for k in range(0, 32, 4):
        a.emit(0xa3); a.imm32(CFG_BUF + k)
    # CreateFileA(CFG_PATH, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, NORMAL, NULL)
    a.push(0); a.push(0x80); a.push(3); a.push(0); a.push(1); a.push(0x80000000); a.push(CFG_PATH)
    a.call_mem(0x48606c)
    a.emit(0x83, 0xf8, 0xff)            # cmp eax, -1
    a.je('lc_extra')
    a.emit(0x89, 0xc6)                  # mov esi, eax
    a.emit(0x83, 0xec, 16)              # sub esp, 16: [esp]=bytesRead
    a.emit(0x89, 0x44, 0x24, 0)         # mov [esp], eax (0)
    a.push(0)                           # lpOverlapped = NULL
    a.emit(0x8d, 0x4c, 0x24, 4); a.emit(0x51)   # lea ecx, [esp+4]; push ecx (&bytesRead)
    a.push(31); a.push(CFG_BUF); a.emit(0x56)
    a.call_mem(0x486074)                # ReadFile
    a.emit(0x56); a.call_mem(0x48607c)  # CloseHandle
    a.emit(0x83, 0xc4, 16)              # add esp, 16
    # cfg format: "<width> <height> <mode> [<mousespeed> <cursorscale> <lightfix>]\r\n"
    a.mov_esi_imm(CFG_BUF)
    a.call('parse_int')                 # W
    a.emit(0x50)                        # push W
    a.call('parse_int')                 # H
    a.emit(0x50)                        # push H
    a.call('parse_int')                 # mode
    a.emit(0x89, 0xc3)                  # mov ebx, eax (mode)
    a.emit(0x59, 0x5a)                  # pop ecx (H); pop edx (W)
    a.emit(0x83, 0xfb, 2)               # cmp ebx, 2
    a.jae('lc_extra')
    a.emit(0x81, 0xfa); a.imm32(320)    # cmp edx, 320
    a.jb('lc_extra')
    a.emit(0x81, 0xfa); a.imm32(7680)
    a.ja('lc_extra')
    a.emit(0x81, 0xf9); a.imm32(240)    # cmp ecx, 240
    a.jb('lc_extra')
    a.emit(0x81, 0xf9); a.imm32(4320)
    a.ja('lc_extra')
    a.emit(0x51, 0x52)                  # push ecx (H); push edx (W)
    a.call('find_or_add')
    a.mov_mem_eax(CUR_RES)
    a.emit(0x89, 0x1d); a.imm32(CUR_MODE)   # mov [CUR_MODE], ebx
    a.label('lc_extra')
    # optional tail (old 3-number cfg leaves defaults 100/100)
    a.call('parse_opt')                 # mouse speed 20..200
    a.emit(0x3d); a.imm32(20)
    a.jb('lc_x1')
    a.emit(0x3d); a.imm32(200)
    a.ja('lc_x1')
    a.mov_mem_eax(SET_MS)
    a.label('lc_x1')
    a.call('parse_opt')                 # cursor scale 50..200
    a.emit(0x3d); a.imm32(50)
    a.jb('lc_done')
    a.emit(0x3d); a.imm32(200)
    a.ja('lc_done')
    a.mov_mem_eax(SET_CS)
    a.call('parse_opt')                 # lighting fix 0..1 (absent -> stays 0)
    a.emit(0x83, 0xf8, 1)
    a.ja('lc_done')
    a.emit(0x85, 0xc0)
    a.js('lc_done')
    a.mov_mem_eax(SET_LF)
    a.label('lc_done')
    a.emit(0x61)                        # popad
    a.emit(0xc3)                        # ret

    # parse_opt: parse int at esi if a digit follows (after whitespace), else -1; advances esi
    a.label('parse_opt')
    a.emit(0x60)                        # pushad
    a.label('po_skip')
    a.emit(0x8a, 0x0e)                  # mov cl, [esi]
    a.emit(0x80, 0xf9, 0x20); a.je('po_next')
    a.emit(0x80, 0xf9, 9); a.je('po_next')
    a.emit(0x80, 0xf9, 10); a.je('po_next')
    a.emit(0x80, 0xf9, 13); a.je('po_next')
    a.jmp('po_chk')
    a.label('po_next')
    a.emit(0x46)                        # inc esi
    a.jmp('po_skip')
    a.label('po_chk')
    a.emit(0x80, 0xf9, 0x30)            # '0'
    a.jb('po_none')
    a.emit(0x80, 0xf9, 0x39)            # '9'
    a.ja('po_none')
    a.call('parse_int')
    a.emit(0x89, 0x44, 0x24, 28)        # mov [esp+28], eax (saved eax)
    a.emit(0x89, 0x74, 0x24, 4)         # mov [esp+4], esi (saved esi: advance)
    a.emit(0x61)                        # popad
    a.emit(0xc3)                        # ret
    a.label('po_none')
    a.emit(0xc7, 0x44, 0x24, 28); a.imm32(0xffffffff)
    a.emit(0x61)
    a.emit(0xc3)

    # parse non-negative int at esi -> eax, advances esi
    a.label('parse_int')
    a.emit(0x31, 0xc0)                  # xor eax, eax
    a.label('pi_skip')
    a.emit(0x8a, 0x0e)                  # mov cl, [esi]
    a.emit(0x80, 0xf9, 0x20)            # ' '
    a.je('pi_next')
    a.emit(0x80, 0xf9, 9)
    a.je('pi_next')
    a.emit(0x80, 0xf9, 10)
    a.je('pi_next')
    a.emit(0x80, 0xf9, 13)
    a.je('pi_next')
    a.emit(0x80, 0xf9, 0)
    a.je('pi_done')
    a.jmp('pi_digits')
    a.label('pi_next')
    a.emit(0x46)                        # inc esi
    a.jmp('pi_skip')
    a.label('pi_digits')
    a.emit(0x0f, 0xb6, 0x0e)            # movzx ecx, byte [esi]
    a.emit(0x83, 0xe9, 0x30)            # sub ecx, '0'
    a.emit(0x83, 0xf9, 9)
    a.ja('pi_done')
    a.emit(0x6b, 0xc0, 10)              # imul eax, eax, 10
    a.emit(0x01, 0xc8)                  # add eax, ecx
    a.emit(0x46)                        # inc esi
    a.jmp('pi_digits')
    a.label('pi_done')
    a.emit(0xc3)                        # ret


def build_writecfg(a):
    a.label('write_cfg')
    a.emit(0x60)                        # pushad
    # CFG_BUF = "<width> <height> <mode> <ms> <cs> <lf>\r\n"
    a.mov_edi_imm(CFG_BUF)
    a.mov_eax_mem(CUR_RES)
    a.emit(0x8b, 0x04, 0x85); a.imm32(MODE_W)
    a.call('putint')
    a.emit(0xc6, 0x07, 0x20, 0x47)      # mov byte [edi],' '; inc edi
    a.mov_eax_mem(CUR_RES)
    a.emit(0x8b, 0x04, 0x85); a.imm32(MODE_H)
    a.call('putint')
    a.emit(0xc6, 0x07, 0x20, 0x47)      # ' '; inc edi
    a.mov_eax_mem(CUR_MODE)
    a.emit(0x04, 0x30)                  # add al, '0'
    a.emit(0x88, 0x07, 0x47)            # mov [edi], al; inc edi
    a.emit(0xc6, 0x07, 0x20, 0x47)      # ' '; inc edi
    a.mov_eax_mem(SET_MS); a.call('putint')
    a.emit(0xc6, 0x07, 0x20, 0x47)
    a.mov_eax_mem(SET_CS); a.call('putint')
    a.emit(0xc6, 0x07, 0x20, 0x47)      # ' '; inc edi
    a.mov_eax_mem(SET_LF); a.call('putint')
    a.emit(0xc6, 0x07, 0x0d, 0x47)      # '\r'; inc edi
    a.emit(0xc6, 0x07, 0x0a, 0x47)      # '\n'; inc edi
    a.mov_eax_imm(CFG_BUF)
    a.emit(0x29, 0xc7)                  # sub edi, CFG_BUF
    a.emit(0x89, 0x3d); a.imm32(CFG_BUF + 28)   # store length
    a.push(0); a.push(0x80); a.push(2); a.push(0); a.push(0); a.push(0x40000000); a.push(CFG_PATH)
    a.call_mem(0x48606c)                # CreateFileA(CREATE_ALWAYS)
    a.emit(0x83, 0xf8, 0xff)
    a.je('wc_done')
    a.emit(0x89, 0xc6)                  # mov esi, eax
    a.emit(0x83, 0xec, 16)              # [esp]=bytesWritten
    a.emit(0x31, 0xc0)
    a.emit(0x89, 0x44, 0x24, 0)
    a.push(0)                           # lpOverlapped = NULL
    a.emit(0x8d, 0x4c, 0x24, 4); a.emit(0x51)   # push &bytesWritten
    a.emit(0xff, 0x35); a.imm32(CFG_BUF + 28)   # push length
    a.push(CFG_BUF)
    a.emit(0x56)
    a.call_mem(0x486078)                # WriteFile
    a.emit(0x56); a.call_mem(0x48607c)  # CloseHandle
    a.emit(0x83, 0xc4, 16)
    a.label('wc_done')
    a.emit(0x61)                        # popad
    a.emit(0xc3)                        # ret


def build_cursor_fix(a):
    """After cursor01/02 sprites are loaded: remember cursor manager and apply
    the configured cursor scale (logical size 48x48 at 100%, even if the texture is 192x192)."""
    a.label('cursor_fix')
    a.emit(0x8b, 0x45, 0xe0)            # mov eax,[ebp-0x20]  (cursor manager)
    a.mov_mem_eax(CURMGR)
    a.call('apply_cursor_scale')
    # emulate clobbered code at 0x4164a0: mov ecx,[ebp-0xc]; mov fs:[0],ecx
    a.emit(0x8b, 0x4d, 0xf4)
    a.emit(0x64, 0x89, 0x0d, 0, 0, 0, 0)
    a.jmp(0x4164aa)

    # apply_cursor_scale: size = round(48 * SET_CS / 100), scale = size / 256.0
    a.label('apply_cursor_scale')
    a.emit(0x60)                        # pushad
    a.mov_eax_mem(CURMGR)
    a.emit(0x85, 0xc0)
    a.je('acs_ret')
    a.emit(0x89, 0xc6)                  # mov esi, eax (manager)
    a.mov_eax_mem(SET_CS)
    a.emit(0x6b, 0xc0, 48)              # imul eax, eax, 48
    a.emit(0x05); a.imm32(50)           # + 50 (round)
    a.emit(0x31, 0xd2)                  # xor edx, edx
    a.mov_ecx_imm(100)
    a.emit(0xf7, 0xf1)                  # div ecx -> eax = size
    a.emit(0x89, 0xc3)                  # mov ebx, eax (size)
    for off, nxt in ((0x78, 'acs_n2'), (0x7c, 'acs_ret')):
        a.emit(0x8b, 0x4e, off)         # mov ecx, [esi+off] (sprite)
        a.emit(0x85, 0xc9)
        a.je(nxt)
        a.emit(0x66, 0x89, 0x99, 0xcc, 0x05, 0, 0)  # mov [ecx+0x5cc], bx
        a.emit(0x66, 0x89, 0x99, 0xce, 0x05, 0, 0)  # mov [ecx+0x5ce], bx
        # linear texture filter (+0x758: 1=POINT, 2=LINEAR): the 1024px texture is
        # minified ~7-9x on screen, point sampling would drop most texels
        a.emit(0x66, 0xc7, 0x81, 0x58, 0x07, 0, 0, 2, 0)  # mov word [ecx+0x758], 2
        # texture is 192x192: draw size = 192 * scale, so scale = size / 192
        a.emit(0x53)                    # push ebx
        a.emit(0xdb, 0x04, 0x24)        # fild dword [esp]
        a.emit(0x83, 0xc4, 4)           # add esp, 4
        a.emit(0xd8, 0x35); a.imm32(F192)   # fdiv dword [F192]
        a.emit(0xd9, 0x91, 0x14, 0x06, 0, 0)   # fst dword [ecx+0x614] (keep value on stack)
        a.emit(0xd9, 0x99, 0x18, 0x06, 0, 0)   # fstp dword [ecx+0x618]
        if nxt == 'acs_n2':
            a.label('acs_n2')
    a.label('acs_ret')
    a.emit(0x61, 0xc3)                  # popad; ret


def build_hd_cutouts(a):
    """2x menu cutouts.  The TGA/cutout loader (0x441440) is hooked after the
    image is loaded: for assets from CUTOUT_2X_HASHES the logical size fields
    (+0x5cc/+0x5ce) are halved and the draw scale (+0x614/+0x618) is set to
    0.5, while the texture stays at 2x resolution.

    The tile vertex builder (0x441cd0) already scales single-tile sprites by
    +0x614/+0x618, but for multi-tile (>256 px) images it draws 256x256 tiles
    unscaled.  For such 0.5-scaled sprites a custom builder emits 128x128
    tiles at 128 px offsets; everything with scale 1.0 or a single tile uses
    the original code."""
    # ---- load hook (patched at 0x441455, returns to 0x441464)
    a.label('cutout_load_hook')
    # emulate: mov ecx,[ebp+8]; push ecx; mov edx,[ebp-8]; mov eax,[edx];
    #          mov ecx,[ebp-8]; call [eax+0x64]
    a.emit(0x8b, 0x4d, 0x08)
    a.emit(0x51)
    a.emit(0x8b, 0x55, 0xf8)
    a.emit(0x8b, 0x02)
    a.emit(0x8b, 0x4d, 0xf8)
    a.emit(0xff, 0x50, 0x64)
    a.emit(0x85, 0xc0)                  # test eax,eax
    a.je('cl_ret')
    a.emit(0x53, 0x56, 0x57)            # push ebx, esi, edi
    a.emit(0x50)                        # push eax (load result)
    # hash last 16 chars of the path, lowercased (djb2)
    a.emit(0x8b, 0x75, 0x08)            # esi = path
    a.emit(0x89, 0xf3)                  # ebx = path
    a.label('cl_scan')
    a.emit(0x80, 0x3b, 0x00)            # cmp byte [ebx],0
    a.je('cl_end')
    a.emit(0x43)                        # inc ebx
    a.jmp('cl_scan')
    a.label('cl_end')
    a.emit(0x89, 0xda)                  # edx = ebx
    a.label('cl_ext')
    a.emit(0x39, 0xf2)                  # cmp edx,esi
    a.jbe('cl_ext_done')
    a.emit(0x4a)                        # dec edx
    a.emit(0x80, 0x3a, 0x2e)            # cmp byte [edx],'.'
    a.jne('cl_ext')
    a.emit(0x89, 0xd3)                  # ebx = edx (trim extension)
    a.label('cl_ext_done')
    a.emit(0x89, 0xda)                  # edx = ebx
    a.label('cl_bs')
    a.emit(0x39, 0xf2)                  # cmp edx,esi
    a.jbe('cl_bs_done')
    a.emit(0x4a)                        # dec edx
    a.emit(0x80, 0x3a, 0x5c)            # cmp byte [edx],'\\'
    a.jne('cl_bs')
    a.emit(0x8d, 0x72, 0x01)            # lea esi,[edx+1]
    a.label('cl_bs_done')
    a.label('cl_start')
    a.mov_ecx_imm(5381)                 # ecx = hash
    a.label('cl_loop')
    a.emit(0x39, 0xde)                  # cmp esi,ebx
    a.jae('cl_hash_done')
    a.emit(0x0f, 0xb6, 0x06)            # movzx eax, byte [esi]
    a.emit(0x3c, 0x41)                  # cmp al,'A'
    a.jb('cl_nol')
    a.emit(0x3c, 0x5a)                  # cmp al,'Z'
    a.ja('cl_nol')
    a.emit(0x04, 0x20)                  # add al,32
    a.label('cl_nol')
    a.emit(0x6b, 0xc9, 0x21)            # imul ecx,ecx,33
    a.emit(0x01, 0xc1)                  # add ecx,eax
    a.emit(0x46)                        # inc esi
    a.jmp('cl_loop')
    a.label('cl_hash_done')
    a.emit(0xbe)                        # mov esi, cutout_hash_table
    a.fix.append(('abs32', len(a.b), 'cutout_hash_table'))
    a.emit(0, 0, 0, 0)
    a.mov_edx_imm(len(CUTOUT_2X_HASHES))
    a.label('cl_cmp')
    a.emit(0x39, 0x0e)                  # cmp [esi],ecx
    a.je('cl_match')
    a.emit(0x83, 0xc6, 0x04)            # add esi,4
    a.emit(0x4a)                        # dec edx
    a.jne('cl_cmp')
    a.jmp('cl_done')
    a.label('cl_match')
    a.emit(0x8b, 0x55, 0xf8)            # edx = this
    a.emit(0x66, 0x8b, 0x82, 0xcc, 0x05, 0, 0)   # mov ax,[edx+0x5cc]
    a.emit(0x66, 0xd1, 0xe8)            # shr ax,1
    a.emit(0x66, 0x89, 0x82, 0xcc, 0x05, 0, 0)   # mov [edx+0x5cc],ax
    a.emit(0x66, 0x8b, 0x82, 0xce, 0x05, 0, 0)   # mov ax,[edx+0x5ce]
    a.emit(0x66, 0xd1, 0xe8)
    a.emit(0x66, 0x89, 0x82, 0xce, 0x05, 0, 0)
    a.emit(0xc7, 0x82, 0x14, 0x06, 0, 0); a.imm32(0x3f000000)  # [edx+0x614]=0.5f
    a.emit(0xc7, 0x82, 0x18, 0x06, 0, 0); a.imm32(0x3f000000)  # [edx+0x618]=0.5f
    a.label('cl_done')
    a.emit(0x58, 0x5f, 0x5e, 0x5b)      # pop eax, edi, esi, ebx
    a.label('cl_ret')
    a.jmp(0x441464)
    # hash table (never executed: previous instruction is a jmp)
    a.label('cutout_hash_table')
    for h in CUTOUT_2X_HASHES:
        a.emit(struct.pack('<I', h))

    # ---- tile builder hook (patched at 0x441cd9, original path <- 0x441ce0)
    a.label('cutout_tile_hook')
    a.emit(0x89, 0x4d, 0x84)            # mov [ebp-0x7c], ecx (this)
    a.emit(0x0f, 0xbf, 0x45, 0x10)      # movsx eax, word [ebp+0x10] (tile index)
    # single tile (cols==1 && rows==1): the original code scales it by +0x614/+0x618
    a.emit(0x8b, 0x91, 0x4c, 0x07, 0, 0)
    a.emit(0x0f, 0xbf, 0x92, 0x42, 0x01, 0, 0)   # cols
    a.emit(0x83, 0xfa, 1)
    a.jne('ct_scale_check')
    a.emit(0x8b, 0x91, 0x4c, 0x07, 0, 0)
    a.emit(0x0f, 0xbf, 0x92, 0x44, 0x01, 0, 0)   # rows
    a.emit(0x83, 0xfa, 1)
    a.jne('ct_scale_check')
    a.jmp(0x441ce0)
    a.label('ct_scale_check')
    # multi-tile: custom path only for sx == sy == 0.5, otherwise original draw
    a.emit(0x8b, 0x91, 0x14, 0x06, 0, 0)         # mov edx,[ecx+0x614]
    a.emit(0x81, 0xfa); a.imm32(0x3f000000)      # cmp edx,0.5f
    a.jne('ct_orig')
    a.emit(0x8b, 0x91, 0x18, 0x06, 0, 0)         # mov edx,[ecx+0x618]
    a.emit(0x81, 0xfa); a.imm32(0x3f000000)
    a.jne('ct_orig')
    # custom builder: 128x128 logical tiles, offsets col*128 / row*128
    a.emit(0x83, 0xec, 0x30)            # sub esp,0x30
    a.emit(0x8b, 0x4d, 0x84)            # ecx = this
    a.emit(0x8b, 0x89, 0x4c, 0x07, 0, 0)         # ecx = res
    a.emit(0x0f, 0xbf, 0x89, 0x42, 0x01, 0, 0)   # ecx = cols
    a.emit(0x99)                        # cdq (eax = tile index)
    a.emit(0xf7, 0xf9)                  # idiv ecx -> eax=row, edx=col
    a.emit(0x69, 0xd2); a.imm32(128)    # imul edx, edx, 128 (offx)
    a.emit(0x69, 0xc0); a.imm32(128)    # imul eax, eax, 128 (offy)
    a.emit(0x89, 0x54, 0x24, 0x18)      # [esp+0x18] = offx int
    a.emit(0x89, 0x44, 0x24, 0x1c)      # [esp+0x1c] = offy int
    a.emit(0xdb, 0x44, 0x24, 0x18)      # fild dword [esp+0x18]
    a.emit(0xd9, 0x5c, 0x24, 0x10)      # [esp+0x10] = offx float
    a.emit(0xdb, 0x44, 0x24, 0x1c)
    a.emit(0xd9, 0x5c, 0x24, 0x14)      # [esp+0x14] = offy float
    # left = x + offx - 0.5; top = y + offy - 0.5
    a.emit(0x8b, 0x45, 0x0c)            # eax = arg2 (x,y)
    a.emit(0xd9, 0x00)                  # fld dword [eax]
    a.emit(0xd8, 0x44, 0x24, 0x10)      # fadd offx
    a.emit(0xd8, 0x25); a.imm32(0x486520)   # fsub 0.5f
    a.emit(0xd9, 0x5c, 0x24, 0x00)      # [esp+0x00] = left
    a.emit(0xd9, 0x40, 0x04)            # fld dword [eax+4] (y)
    a.emit(0xd8, 0x44, 0x24, 0x14)      # fadd offy
    a.emit(0xd8, 0x25); a.imm32(0x486520)
    a.emit(0xd9, 0x5c, 0x24, 0x04)      # [esp+0x04] = top
    # right = left + 128; bottom = top + 128
    a.emit(0xd9, 0x44, 0x24, 0x00)
    a.emit(0xd8, 0x05); a.imm32(F128)
    a.emit(0xd9, 0x5c, 0x24, 0x08)      # [esp+0x08] = right
    a.emit(0xd9, 0x44, 0x24, 0x04)
    a.emit(0xd8, 0x05); a.imm32(F128)
    a.emit(0xd9, 0x5c, 0x24, 0x0c)      # [esp+0x0c] = bottom
    # lock vertex buffer: [arg1 vtable+0x2c](arg1, 0, 0x60, &ptr, 0x2000)
    a.push(0x2000)
    a.emit(0x8d, 0x55, 0xf8)            # lea edx,[ebp-8]
    a.emit(0x52)                        # push edx
    a.push(0x60)
    a.push(0)
    a.emit(0x8b, 0x45, 0x08)            # eax = arg1 (lock object)
    a.emit(0x8b, 0x08)                  # ecx = [eax] vtable
    a.emit(0x8b, 0x55, 0x08)            # edx = arg1
    a.emit(0x52)                        # push edx
    a.emit(0xff, 0x51, 0x2c)            # call [ecx+0x2c]
    a.emit(0x85, 0xc0)                  # test eax,eax
    a.je('ct_locked')
    a.emit(0x83, 0xc4, 0x30)            # add esp,0x30
    a.jmp(0x442052)                     # original epilogue
    a.label('ct_locked')
    a.emit(0x8b, 0x55, 0xf8)            # mov edx,[ebp-8] vertex ptr

    def put(off, esp_off):
        a.emit(0x8b, 0x4c, 0x24, esp_off)        # mov ecx,[esp+esp_off]
        if off < 0x80:
            a.emit(0x89, 0x4a, off)              # mov [edx+off],ecx
        else:
            a.emit(0x89, 0x8a); a.imm32(off)     # mov [edx+off],ecx
    def puti(off, val):
        if off < 0x80:
            a.emit(0xc7, 0x42, off); a.imm32(val)
        else:
            a.emit(0xc7, 0x82); a.imm32(off); a.imm32(val)

    # v0: left,bottom, z=0, rhw=1, u=0, v=1
    put(0x00, 0x00); put(0x04, 0x0c); puti(0x08, 0); puti(0x0c, 0x3f800000)
    puti(0x10, 0); puti(0x14, 0x3f800000)
    # v1: left,top, u=0, v=0
    put(0x18, 0x00); put(0x1c, 0x04); puti(0x20, 0); puti(0x24, 0x3f800000)
    puti(0x28, 0); puti(0x2c, 0)
    # v2: right,bottom, u=1, v=1
    put(0x30, 0x08); put(0x34, 0x0c); puti(0x38, 0); puti(0x3c, 0x3f800000)
    puti(0x40, 0x3f800000); puti(0x44, 0x3f800000)
    # v3: right,top, u=1, v=0
    put(0x48, 0x08); put(0x4c, 0x04); puti(0x50, 0); puti(0x54, 0x3f800000)
    puti(0x58, 0x3f800000); puti(0x5c, 0)
    a.emit(0x83, 0xc4, 0x30)            # add esp,0x30
    a.jmp(0x442046)                     # original tail: unlock + epilogue
    a.label('ct_orig')
    a.jmp(0x441ce0)


def build_hd_title01(a):
    """2x full-screen cutout (title01, 1600x1200).  The default TGA loader splits
    the image into 256x256 tiles stored in res+0x100[0..15]; 1600x1200 needs
    7x5 = 35 tiles and overflows that array.  Hooked at 0x440e74 (inside
    0x440e60, after its prologue): for title01 create one 1600x1200 texture,
    store it as the only tile (cols = rows = frames = 1), set the logical size
    to 800x600 and the draw scale to 800/256 x 600/256 so the original
    single-tile path of 0x441cd0 draws a full-screen quad."""
    HDR = -0x210; HFILE = -0x1b8; FSIZE = -0x1b4; BUF = -0x1b0; NREAD = -0x1ac
    SRC = -0x1a8; TILE = -0x1a4; SURF = -0x1a0
    RL = -0x19c; RT = -0x198; RR = -0x194; RB = -0x190; TMP = -0x18c

    def ld_r(reg_op, disp):          # mov reg,[ebp+disp32]
        a.emit(0x8b, reg_op, 0x85 if reg_op in (0x85, 0x8d, 0x95, 0x9d, 0xb5) else 0)
    # explicit encoders (ModRM: eax=85 ecx=8d edx=95 ebx=9d ebp=ad)
    def L(reg, disp):
        modrm = {'eax':0x85,'ecx':0x8d,'edx':0x95,'ebx':0x9d,'esi':0xb5,'edi':0xbd}[reg]
        a.emit(0x8b, modrm); a.imm32(disp & 0xffffffff)
    def S(reg, disp):
        modrm = {'eax':0x85,'ecx':0x8d,'edx':0x95,'ebx':0x9d,'esi':0xb5,'edi':0xbd}[reg]
        a.emit(0x89, modrm); a.imm32(disp & 0xffffffff)
    def LEA(reg, disp):
        modrm = {'eax':0x85,'ecx':0x8d,'edx':0x95,'ebx':0x9d}[reg]
        a.emit(0x8d, modrm); a.imm32(disp & 0xffffffff)
    def PUSH(disp):
        a.emit(0xff, 0xb5); a.imm32(disp & 0xffffffff)
    def MI(disp, val):               # mov dword [ebp+disp], imm32
        a.emit(0xc7, 0x85); a.imm32(disp & 0xffffffff); a.imm32(val)
    def MW(disp, val):               # mov word [ebp+disp], imm16
        a.emit(0x66, 0xc7, 0x85); a.imm32(disp & 0xffffffff); a.emit(val & 0xff, (val >> 8) & 0xff)

    a.label('tga_loader_hook')
    a.emit(0x53)                     # push ebx
    a.emit(0x81, 0xec); a.imm32(0x90)    # sub esp,0x90
    # hash last 16 chars of path ([ebp+0xc]), lowercased, djb2
    a.emit(0x8b, 0xb5); a.imm32(0x0c)     # mov esi,[ebp+0xc] (path)
    a.emit(0x89, 0xf3)                  # ebx = path
    a.label('tl_scan')
    a.emit(0x80, 0x3b, 0x00)            # cmp byte [ebx],0
    a.je('tl_end')
    a.emit(0x43)                        # inc ebx
    a.jmp('tl_scan')
    a.label('tl_end')
    a.emit(0x89, 0xda)                  # edx = ebx
    a.label('tl_ext')
    a.emit(0x39, 0xf2)                  # cmp edx,esi
    a.jbe('tl_ext_done')
    a.emit(0x4a)                        # dec edx
    a.emit(0x80, 0x3a, 0x2e)            # cmp byte [edx],'.'
    a.jne('tl_ext')
    a.emit(0x89, 0xd3)                  # ebx = edx (trim extension)
    a.label('tl_ext_done')
    a.emit(0x89, 0xda)                  # edx = ebx
    a.label('tl_bs')
    a.emit(0x39, 0xf2)                  # cmp edx,esi
    a.jbe('tl_bs_done')
    a.emit(0x4a)                        # dec edx
    a.emit(0x80, 0x3a, 0x5c)            # cmp byte [edx],'\\'
    a.jne('tl_bs')
    a.emit(0x8d, 0x72, 0x01)            # lea esi,[edx+1]
    a.label('tl_bs_done')
    a.label('tl_start')
    a.mov_ecx_imm(5381)
    a.label('tl_loop')
    a.emit(0x39, 0xde)               # cmp esi,ebx
    a.jae('tl_hash_done')
    a.emit(0x0f, 0xb6, 0x06)         # movzx eax,byte [esi]
    a.emit(0x3c, 0x41)               # cmp al,'A'
    a.jb('tl_nol')
    a.emit(0x3c, 0x5a)               # cmp al,'Z'
    a.ja('tl_nol')
    a.emit(0x04, 0x20)               # add al,32
    a.label('tl_nol')
    a.emit(0x6b, 0xc9, 0x21)         # imul ecx,ecx,33
    a.emit(0x01, 0xc1)               # add ecx,eax
    a.emit(0x46)                     # inc esi
    a.jmp('tl_loop')
    a.label('tl_hash_done')
    a.emit(0x81, 0xf9); a.imm32(CUTOUT_TITLE01_HASH)   # cmp ecx,title01
    a.je('tl_accept')
    # chapter loading backgrounds (ChapterNN): same single-texture path
    a.emit(0xbe)                        # mov esi, loading_bg_hash_table
    a.fix.append(('abs32', len(a.b), 'loading_bg_hash_table'))
    a.emit(0, 0, 0, 0)
    a.mov_edx_imm(len(LOADING_BG_HASHES))
    a.label('tl_cmp')
    a.emit(0x39, 0x0e)                  # cmp [esi],ecx
    a.je('tl_accept')
    a.emit(0x83, 0xc6, 0x04)            # add esi,4
    a.emit(0x4a)                        # dec edx
    a.jne('tl_cmp')
    # HD cursors (cursor01/02): same single-texture path
    a.emit(0xbe)                        # mov esi, cursor_hash_table
    a.fix.append(('abs32', len(a.b), 'cursor_hash_table'))
    a.emit(0, 0, 0, 0)
    a.mov_edx_imm(len(CURSOR_HASHES))
    a.label('tl_ccmp')
    a.emit(0x39, 0x0e)                  # cmp [esi],ecx
    a.je('tl_accept')
    a.emit(0x83, 0xc6, 0x04)            # add esi,4
    a.emit(0x4a)                        # dec edx
    a.jne('tl_ccmp')
    a.jmp('tl_orig')
    a.label('tl_accept')

    # copy path [ebp+0xc] to local buffer [ebp-0x108] and swap the extension
    # like the original loader does: "tga" -> "sba" (0x439470(buf, "sbx"))
    a.emit(0x8b, 0xb5); a.imm32(0x0c)          # mov esi,[ebp+0xc] (path)
    a.emit(0x8d, 0xbd); a.imm32(0xfffffef8)    # lea edi,[ebp-0x108]
    a.label('tl_copy')
    a.emit(0xac)                               # lodsb
    a.emit(0xaa)                               # stosb
    a.emit(0x84, 0xc0)                         # test al,al
    a.jne('tl_copy')
    a.push(0x48dba4)                           # push "sbx" (extension map)
    a.emit(0x8d, 0x85); a.imm32(0xfffffef8)    # lea eax,[ebp-0x108]
    a.emit(0x50)                               # push eax
    a.call(0x439470)                           # rewrite ".tga" -> ".sba"
    a.emit(0x83, 0xc4, 0x08)                   # add esp,8

    # ---- CreateFileA(buf, GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, 0x08000000, 0)
    a.push(0); a.push(0x08000000); a.push(3); a.push(0); a.push(3); a.push(0x80000000)
    a.emit(0x8d, 0x85); a.imm32(0xfffffef8)    # lea eax,[ebp-0x108]
    a.emit(0x50)                               # push eax
    a.call_mem(0x48606c)
    S('eax', HFILE)
    a.emit(0x83, 0xf8, 0xff)         # cmp eax,-1

    a.je('tl_fail')
    a.push(0)
    a.emit(0xff, 0xb5); a.imm32(HFILE)         # push [HFILE]
    a.call_mem(0x486068)             # GetFileSize
    S('eax', FSIZE)
    a.emit(0xff, 0xb5); a.imm32(FSIZE)         # push size
    a.call(0x479823)                 # alloc
    a.emit(0x83, 0xc4, 0x04)         # add esp,4
    S('eax', BUF)
    a.emit(0x85, 0xc0)               # test eax,eax

    a.je('tl_closefail')
    # ReadFile(h, buf, size, &nread, 0)
    a.push(0)
    LEA('eax', NREAD); a.emit(0x50)
    a.emit(0xff, 0xb5); a.imm32(FSIZE)
    a.emit(0xff, 0xb5); a.imm32(BUF)
    a.emit(0xff, 0xb5); a.imm32(HFILE)
    a.call_mem(0x486074)
    a.emit(0xff, 0xb5); a.imm32(HFILE)
    a.call_mem(0x48607c)             # CloseHandle
    # parse header
    LEA('eax', HDR); a.emit(0x50)
    a.emit(0xff, 0xb5); a.imm32(NREAD)
    a.emit(0xff, 0xb5); a.imm32(BUF)
    a.call(0x44b8a2)
    a.emit(0x85, 0xc0)
    a.jl('tl_freefail')

    # source texture via dev+0x6c (out, fmt, h, w, this)
    LEA('eax', SRC); a.emit(0x50)
    a.emit(0x8b, 0x85); a.imm32(HDR + 0x10); a.emit(0x50)
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 4); a.emit(0x50)
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 0); a.emit(0x50)
    a.mov_ecx_mem(0x494ff8)
    a.emit(0x8b, 0x11)               # mov edx,[ecx]
    a.emit(0x51)                     # push ecx (this)
    a.emit(0xff, 0x52, 0x6c)         # call [edx+0x6c]
    a.emit(0x85, 0xc0)
    a.jl('tl_freefail')

    # 0x44bf78(src, 0, 0, buf, nread, 0, 1, 0, 0)
    a.push(0); a.push(0); a.push(1); a.push(0)
    a.emit(0xff, 0xb5); a.imm32(NREAD)
    a.emit(0xff, 0xb5); a.imm32(BUF)
    a.push(0); a.push(0)
    a.emit(0xff, 0xb5); a.imm32(SRC)
    a.call(0x44bf78)
    a.emit(0xff, 0xb5); a.imm32(BUF)
    a.call(0x479818)                 # free buffer
    a.emit(0x83, 0xc4, 0x04)
    # 0x44beb1(dev, w, h, 1, 0, 0x15, 1, &tile)
    LEA('eax', TILE); a.emit(0x50)
    a.push(1); a.push(0x15); a.push(0); a.push(1)
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 4); a.emit(0x50)
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 0); a.emit(0x50)
    a.mov_ecx_mem(0x494ff8)
    a.emit(0x51)
    a.call(0x44beb1)
    a.emit(0x85, 0xc0)
    a.jl('tl_rel_src')

    # surface = tile->vtable+0x3c(tile, 0, &surf)
    LEA('eax', SURF); a.emit(0x50)
    a.push(0)
    a.emit(0x8b, 0x95); a.imm32(TILE)      # mov edx,[TILE]
    a.emit(0x89, 0xd1)               # mov ecx,edx
    a.emit(0x8b, 0x02)               # mov eax,[edx]
    a.emit(0x52)                     # push edx
    a.emit(0xff, 0x50, 0x3c)         # call [eax+0x3c]
    # rect = {0, 0, w, h}; tmp = 0
    MI(RL, 0); MI(RT, 0)
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 0); S('eax', RR)
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 4); S('eax', RB)
    MI(TMP, 0)
    # 0x44c030(surf, 0, &srcRect, src, 0, &dstRect, 1, 0)
    # (arg3 is RECT* srcRect, arg6 is RECT* dstRect; both full image here)
    a.push(0); a.push(1)
    LEA('eax', RL); a.emit(0x50)          # &dstRect
    a.push(0)
    a.emit(0xff, 0xb5); a.imm32(SRC)
    LEA('eax', RL); a.emit(0x50)          # &srcRect
    a.push(0)
    a.emit(0xff, 0xb5); a.imm32(SURF)
    a.call(0x44c030)
    # release surface and source
    a.emit(0x8b, 0x95); a.imm32(SURF)
    a.emit(0x89, 0xd1, 0x8b, 0x02, 0x51, 0xff, 0x50, 0x08)
    a.emit(0x8b, 0x95); a.imm32(SRC)
    a.emit(0x89, 0xd1, 0x8b, 0x02, 0x51, 0xff, 0x50, 0x08)
    # res: tiles[0] = tile, frames = cols = rows = 1
    a.emit(0x8b, 0x55, 0x08)         # mov edx,[ebp+8]
    a.emit(0x8b, 0x85); a.imm32(TILE)
    a.emit(0x89, 0x82); a.imm32(0x100)
    MW_res = None
    a.emit(0x66, 0xc7, 0x82); a.imm32(0x140); a.emit(1, 0)
    a.emit(0x66, 0xc7, 0x82); a.imm32(0x142); a.emit(1, 0)
    a.emit(0x66, 0xc7, 0x82); a.imm32(0x144); a.emit(1, 0)
    # this: logical 800x600, scale 800/256 x 600/256, alpha blend flag
    a.emit(0x8b, 0x8d); a.imm32(-0x178)    # mov ecx,[ebp-0x178]
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 0)   # movsx eax,word [HDR]
    a.emit(0xd1, 0xf8)               # sar eax,1
    a.emit(0x66, 0x89, 0x81); a.imm32(0x5cc)
    a.emit(0x0f, 0xbf, 0x85); a.imm32(HDR + 4)
    a.emit(0xd1, 0xf8)
    a.emit(0x66, 0x89, 0x81); a.imm32(0x5ce)
    a.emit(0xc7, 0x81); a.imm32(0x614); a.imm32(0x40480000)
    a.emit(0xc7, 0x81); a.imm32(0x618); a.imm32(0x40160000)
    a.emit(0x83, 0x7d, 0x10, 0x00)   # cmp dword [ebp+0x10],0
    a.je('tl_noblend')
    a.emit(0x83, 0xb9); a.imm32(0x5d8); a.emit(0x00)
    a.jne('tl_noblend')
    a.emit(0xc7, 0x81); a.imm32(0x5d8); a.imm32(1)
    a.label('tl_noblend')
    a.mov_eax_imm(1)
    a.jmp('tl_done')
    a.label('tl_fail')
    a.emit(0x31, 0xc0)               # xor eax,eax
    a.jmp('tl_done')
    a.label('tl_freefail')
    a.emit(0xff, 0xb5); a.imm32(BUF)
    a.call(0x479818)
    a.emit(0x83, 0xc4, 0x04)
    a.label('tl_closefail')
    a.emit(0xff, 0xb5); a.imm32(HFILE)
    a.call_mem(0x48607c)
    a.emit(0x31, 0xc0)
    a.jmp('tl_done')
    a.label('tl_rel_src')
    a.emit(0x8b, 0x95); a.imm32(SRC)
    a.emit(0x89, 0xd1, 0x8b, 0x02, 0x51, 0xff, 0x50, 0x08)
    a.emit(0x31, 0xc0)
    a.label('tl_done')
    a.emit(0x81, 0xc4); a.imm32(0x90)    # add esp,0x90
    a.emit(0x5b, 0x5f, 0x5e)         # pop ebx, edi, esi
    a.emit(0x89, 0xec, 0x5d)         # mov esp,ebp; pop ebp
    a.emit(0xc2, 0x0c, 0x00)         # ret 0xc
    a.label('tl_orig')
    a.emit(0x81, 0xc4); a.imm32(0x90)
    a.emit(0x5b)                     # pop ebx
    a.emit(0x8d, 0x95); a.imm32(-0x108)  # lea edx,[ebp-0x108]
    a.jmp(0x440e7a)
    a.label('loading_bg_hash_table')
    for h in LOADING_BG_HASHES:
        a.emit(struct.pack('<I', h))
    a.label('cursor_hash_table')
    for h in CURSOR_HASHES:
        a.emit(struct.pack('<I', h))


def build_hd_font(a):
    """HD text/subtitle font atlases.

    The engine rasterises its 4 GDI fonts (CyrillicHover 16pt bold, Arial
    14pt x3) once into 1024x1024 A4R4G4B4 textures.  At 1080p+ the ~21px
    glyphs are magnified 2.4x+ and 4-bit alpha makes text blurry.  The atlas
    builder (0x40afb0) is retargeted: atlas 1024 -> 2048 with supersample
    factor +0x6c = 4.0 (GDI rasterises the font ~85 px; the device
    MaxTextureWidth is >= 4096, so the atlas is not clamped), texture format
    A8R8G8B8 (0x15) with the full 8-bit coverage as alpha, LINEAR
    MIN/MAG filters in 0x40b610, and the three text advance calculations
    that missed the /(+0x6c) factor are fixed."""
    # DIB -> texture copy, replaces 0x40b531..0x40b5a9 (returns to loop head 0x40b511)
    a.label('font_copy_px')
    a.emit(0x8b, 0x8d); a.imm32(-0x150)      # mov ecx,[ebp-0x150]
    a.emit(0x8b, 0x51, 0x64)                 # mov edx,[ecx+0x64]
    a.emit(0x0f, 0xaf, 0x95); a.imm32(-0x13c)  # imul edx,[ebp-0x13c]
    a.emit(0x03, 0x95); a.imm32(-0x130)      # add edx,[ebp-0x130]
    a.emit(0x8b, 0x45, 0xf8)                 # mov eax,[ebp-8] (DIB bits)
    a.emit(0x0f, 0xb6, 0x0c, 0x90)           # movzx ecx,byte [eax+edx*4]
    a.emit(0x88, 0x4d, 0xfc)                 # mov [ebp-4],cl
    a.emit(0x85, 0xc9)                       # test ecx,ecx
    a.je('fcp_zero')
    a.emit(0xc1, 0xe1, 0x18)                 # shl ecx,24
    a.emit(0x81, 0xc9); a.imm32(0x00ffffff)  # or ecx,0xffffff
    a.emit(0x8b, 0x85); a.imm32(-0x138)      # mov eax,[ebp-0x138]
    a.emit(0x89, 0x08)                       # mov [eax],ecx
    a.emit(0x83, 0xc0, 0x04)                 # add eax,4
    a.emit(0x89, 0x85); a.imm32(-0x138)      # mov [ebp-0x138],eax
    a.jmp(0x40b511)
    a.label('fcp_zero')
    a.emit(0x8b, 0x85); a.imm32(-0x138)
    a.emit(0xc7, 0x00); a.imm32(0)           # mov dword [eax],0
    a.emit(0x83, 0xc0, 0x04)
    a.emit(0x89, 0x85); a.imm32(-0x138)
    a.jmp(0x40b511)

    # measure (0x40bb10) line height: (v1-v0)*[+0x68]/[+0x6c]
    # patch 0x40bb4b..0x40bb54 (mov [ebp-0x28],0 + fimul [ebp-0x2c])
    a.label('font_adv_ml')
    a.emit(0xc7, 0x45, 0xd8); a.imm32(0)     # mov dword [ebp-0x28],0
    a.emit(0xda, 0x4d, 0xd4)                 # fimul [ebp-0x2c]
    a.emit(0x8b, 0x55, 0xdc)                 # mov edx,[ebp-0x24]
    a.emit(0xd8, 0xb2); a.imm32(0x6c)        # fdiv dword [edx+0x6c]
    a.jmp(0x40bb55)

    # measure (0x40bb10) glyph advance: (u1-u0)*[+0x64]/[+0x6c]
    # patch 0x40bc00..0x40bc09 (mov [ebp-0x30],0 + fimul [ebp-0x34])
    a.label('font_adv_mg')
    a.emit(0xc7, 0x45, 0xd0); a.imm32(0)     # mov dword [ebp-0x30],0
    a.emit(0xda, 0x4d, 0xcc)                 # fimul [ebp-0x34]
    a.emit(0x8b, 0x4d, 0xdc)                 # mov ecx,[ebp-0x24]
    a.emit(0xd8, 0xb1); a.imm32(0x6c)        # fdiv dword [ecx+0x6c]
    a.jmp(0x40bc0a)

    # draw (0x40bc50) '\n' line step: (v1-v0)*[+0x68]/[+0x6c]
    # patch 0x40bdac..0x40bdbe (mov ecx,[eax+0x68] .. fimul [ebp-0x1e8])
    a.label('font_adv_dl')
    a.emit(0x8b, 0x48, 0x68)                 # mov ecx,[eax+0x68]
    a.emit(0x89, 0x8d); a.imm32(-0x1e8)      # mov [ebp-0x1e8],ecx
    a.emit(0xc7, 0x85); a.imm32(-0x1e4); a.imm32(0)
    a.emit(0xda, 0x8d); a.imm32(-0x1e8)      # fimul [ebp-0x1e8]
    a.emit(0x8b, 0x8d); a.imm32(-0x1e0)      # mov ecx,[ebp-0x1e0]
    a.emit(0xd8, 0xb1); a.imm32(0x6c)        # fdiv dword [ecx+0x6c]
    a.jmp(0x40bdc5)


# ---- lighting overexposure fix (experimental; active only when SET_LF != 0) ----
# Hooked D3D8 calls: SetLight (lights scaled + copied to scratch), SetRenderState
# (only D3DRS_AMBIENT value scaled). Materials / 2D tint path are untouched.
LF_SCRATCH = HD_DATA + 0x800    # 104-byte D3DLIGHT8 copy
LF_K       = HD_DATA + 0x880    # float factor (set by apply_patch)
LF_K_INT   = 184                # round(0.72 * 256) for D3DCOLOR channels
LF_SL_RGB  = (4, 8, 12, 20, 24, 28, 36, 40, 44)   # Diffuse / Specular / Ambient RGB
LF_SL_SITES = [(0x41d4f5, 0), (0x41d5c1, 1), (0x41d762, 2), (0x41dd49, 2), (0x41af63, 1)]
LF_RS_SITES = [(0x41d936, 0), (0x41d952, 0), (0x421467, 1), (0x4219c8, 2), (0x4219e3, 2)]


def build_lf_fix(a):
    for i, (va, reg) in enumerate(LF_SL_SITES):
        pas = 'lf_sl_pass_%d' % i
        a.label('lf_sl_%d' % i)
        a.emit(0x60)                              # pushad
        a.mov_eax_mem(SET_LF)
        a.emit(0x85, 0xc0); a.je(pas)
        a.emit(0x8b, 0x74, 0x24, 44)              # esi = light ptr (arg2)
        a.emit(0x85, 0xf6); a.je(pas)
        a.mov_edi_imm(LF_SCRATCH)
        a.mov_ecx_imm(26)
        a.emit(0xf3, 0xa5)                        # copy D3DLIGHT8
        for off in LF_SL_RGB:
            a.emit(0xd9, 0x05); a.imm32(LF_SCRATCH + off)   # fld dword [scratch+off]
            a.emit(0xd8, 0x0d); a.imm32(LF_K)               # fmul dword [LF_K]
            a.emit(0xd9, 0x1d); a.imm32(LF_SCRATCH + off)   # fstp dword [scratch+off]
        a.emit(0xc7, 0x44, 0x24, 44); a.imm32(LF_SCRATCH)   # arg2 = scratch
        a.label(pas)
        a.emit(0x61)
        a.emit(0xff, 0xa0 | reg); a.imm32(0xb0)   # jmp [this_vtable+0xb0]
    for i, (va, reg) in enumerate(LF_RS_SITES):
        pas = 'lf_rs_pass_%d' % i
        a.label('lf_rs_%d' % i)
        a.emit(0x60)                              # pushad
        a.mov_eax_mem(SET_LF)
        a.emit(0x85, 0xc0); a.je(pas)
        a.emit(0x83, 0x7c, 0x24, 40, 0x8b)        # cmp dword [esp+40], D3DRS_AMBIENT
        a.jne(pas)
        a.emit(0x8b, 0x54, 0x24, 44)              # edx = value (0xAARRGGBB)
        a.emit(0x89, 0xd0, 0xc1, 0xe8, 16, 0x25); a.imm32(0xff)   # eax = R
        a.emit(0x69, 0xc0); a.imm32(LF_K_INT)
        a.emit(0xc1, 0xe8, 8, 0xc1, 0xe0, 16, 0x89, 0xc3)          # ebx = R' << 16
        a.emit(0x89, 0xd0, 0xc1, 0xe8, 8, 0x25); a.imm32(0xff)    # eax = G
        a.emit(0x69, 0xc0); a.imm32(LF_K_INT)
        a.emit(0xc1, 0xe8, 8, 0xc1, 0xe0, 8, 0x09, 0xc3)           # or ebx, G' << 8
        a.emit(0x89, 0xd0, 0x25); a.imm32(0xff)                   # eax = B
        a.emit(0x69, 0xc0); a.imm32(LF_K_INT)
        a.emit(0xc1, 0xe8, 8, 0x09, 0xc3)                         # or ebx, B'
        a.emit(0x81, 0xe2); a.imm32(0xff000000)                   # edx = A
        a.emit(0x09, 0xd3)                                        # ebx |= A
        a.emit(0x89, 0x5c, 0x24, 44)              # value = ebx
        a.label(pas)
        a.emit(0x61)
        a.emit(0xff, 0xa0 | reg); a.imm32(0xc8)   # jmp [this_vtable+0xc8]


# ---- HD textures for Granny 3D models (Lanczos 2x/4x + unsharp, files in HD\tex3d) ----
# Post-hook at 0x422380 (granny texture -> D3D8): after the original creates + fills the D3D
# texture, hash its pixels (same FNV pair as patch/make_tex3d.py). If HD\tex3d\<hash>.bnd exists,
# create an HD A8R8G8B8 texture, upload the HD pixels and put it into result[4] (old one released).
# Any failure keeps the original texture (fallback).
TEX_CREATE_VA = 0x422380
TEX_PATH   = HD_DATA + 0x2000   # 0x140: "<dir>\\HD\\tex3d\\<hash>.bnd"
DT_LR      = HD_DATA + 0x980    # 8: D3DLOCKED_RECT of the original texture
DT_LR2     = HD_DATA + 0x988    # 8: D3DLOCKED_RECT of the HD texture
TEX_RET    = HD_DATA + 0x990    # saved caller return address (0x422380 is ret 0xc)
TEX_DEV    = HD_DATA + 0x994    # arg1: IDirect3DDevice8*
TEX_RES    = HD_DATA + 0x998    # arg2: result struct {gr2 id, IDirect3DTexture8*}
TEX_GT     = HD_DATA + 0x99c    # arg3: granny texture (w +8, h +0xc)
TEX_NEWTEX = HD_DATA + 0x9a0    # created HD texture
DT_HANDLE  = HD_DATA + 0x9a4    # file handle
DT_HDR     = HD_DATA + 0x9a8    # 0x20: .bnd header read buffer / scratch
DT_WR      = HD_DATA + 0x9c8    # bytes read/written
TEX_HEX    = HD_DATA + 0x9d0    # "0123456789abcdef" (apply_patch)
TEX_SUB    = HD_DATA + 0x9e8    # "HD\tex3d\" (apply_patch)
TEX_SUBLEN = 9
DT_ROW     = HD_DATA + 0x1000   # 4096: one HD row (when pitch != rowbytes)


def build_tex_hd(a):
    def push_mem(addr):
        a.emit(0xff, 0x35); a.imm32(addr)

    a.label('tex_hd')
    a.emit(0x8f, 0x05); a.imm32(TEX_RET)          # pop dword [TEX_RET]
    a.emit(0x60)                                  # pushad: [esp+32]=arg1, +36=arg2, +40=arg3
    a.emit(0x8b, 0x44, 0x24, 32); a.mov_mem_eax(TEX_DEV)
    a.emit(0x8b, 0x44, 0x24, 36); a.mov_mem_eax(TEX_RES)
    a.emit(0x8b, 0x44, 0x24, 40); a.mov_mem_eax(TEX_GT)
    a.emit(0x61)                                  # popad
    a.push_label('tex_cont')
    a.jmp('tex_stub')
    a.label('tex_cont')                           # original returned (its 3 args already popped)
    a.emit(0x60)                                  # pushad
    a.mov_ebx_mem(TEX_GT)
    a.emit(0x85, 0xdb); a.je('td_done')
    a.mov_eax_mem(TEX_RES)
    a.emit(0x8b, 0x70, 0x04)                      # esi = original texture
    a.emit(0x85, 0xf6); a.je('td_done')
    a.emit(0x8b, 0x43, 0x08)                      # eax = w
    a.emit(0x8b, 0x4b, 0x0c)                      # ecx = h
    a.emit(0x85, 0xc0); a.je('td_done')
    a.emit(0x85, 0xc9); a.je('td_done')
    a.emit(0x3d); a.imm32(1024); a.ja('td_done')
    a.emit(0x81, 0xf9); a.imm32(1024); a.ja('td_done')
    # LockRect(tex, 0, &DT_LR, 0, 0)
    a.push(0); a.push(0); a.push(DT_LR); a.push(0); a.emit(0x56)
    a.emit(0x8b, 0x06); a.emit(0xff, 0x50, 0x40)
    a.emit(0x85, 0xc0); a.jne('td_done')
    # hash original pixels: h1=FNV1a, h2=djb2-ish over dwords, row by row (pitch aware)
    a.emit(0xbe); a.imm32(0x811c9dc5)             # esi = h1
    a.emit(0xbf); a.imm32(5381)                   # edi = h2
    a.mov_ebp_mem = None
    a.emit(0x8b, 0x2d); a.imm32(DT_LR + 4)        # ebp = pBits
    a.mov_ebx_mem(TEX_GT)
    a.emit(0x8b, 0x5b, 0x0c)                      # ebx = rows (h)
    a.label('td_hrow')
    a.emit(0x85, 0xdb); a.jle('td_hdone')
    a.mov_ecx_mem(TEX_GT)
    a.emit(0x8b, 0x49, 0x08)                      # ecx = dwords per row (w)
    a.label('td_hcol')
    a.emit(0x85, 0xc9); a.jle('td_hcol_done')
    a.emit(0x8b, 0x45, 0x00)                      # eax = [ebp]
    a.emit(0x31, 0xc6)                            # xor esi, eax
    a.emit(0x69, 0xf6); a.imm32(0x01000193)       # imul esi, esi, FNV_PRIME
    a.emit(0x6b, 0xff, 0x21)                      # imul edi, edi, 33
    a.emit(0x01, 0xc7)                            # add edi, eax
    a.emit(0x83, 0xc5, 4)                         # add ebp, 4
    a.emit(0x49); a.jmp('td_hcol')
    a.label('td_hcol_done')
    a.mov_eax_mem(TEX_GT)
    a.emit(0x8b, 0x40, 0x08); a.emit(0xc1, 0xe0, 2)   # eax = w*4 (rowbytes)
    a.emit(0x8b, 0x15); a.imm32(DT_LR)                # edx = pitch
    a.emit(0x29, 0xc2)                                # sub edx, eax
    a.emit(0x01, 0xd5)                                # add ebp, edx
    a.emit(0x4b); a.jmp('td_hrow')
    a.label('td_hdone')
    a.mov_mem_esi(DT_HDR + 0x18)                  # stash h1
    a.mov_mem_edi(DT_HDR + 0x1c)                  # stash h2
    # UnlockRect(tex, 0)
    a.mov_eax_mem(TEX_RES)
    a.emit(0x8b, 0x50, 0x04)                      # edx = tex
    a.push(0); a.emit(0x52)                       # push 0 (Level); push edx
    a.emit(0x8b, 0x02); a.emit(0xff, 0x50, 0x44)  # call [eax+0x44] UnlockRect
    # build path: TEX_PATH = GetModuleFileNameA() -> truncate after last backslash -> "HD\tex3d\"
    a.push(260); a.push(TEX_PATH); a.push(0); a.call_mem(0x486170)
    a.emit(0x85, 0xc0); a.jle('td_done')
    a.mov_edi_imm(TEX_PATH)
    a.emit(0x01, 0xc7)                            # edi -> NUL terminator of exe path
    a.mov_ecx_imm(260)
    a.label('td_dscan')
    a.emit(0x4f)                                  # dec edi
    a.emit(0x80, 0x3f, 0x5c)                      # cmp byte [edi], backslash
    a.je('td_dscan_done')
    a.emit(0x49); a.emit(0x75, 0xf3)              # dec ecx; jnz td_dscan (rel8 -13)
    a.label('td_dscan_done')
    a.emit(0x47)                                  # inc edi -> right after the backslash
    a.mov_esi_imm(TEX_SUB)
    a.mov_ecx_imm(TEX_SUBLEN)
    a.emit(0xfc)                                  # cld
    a.emit(0xf3, 0xa4)                            # rep movsb
    a.mov_eax_mem(DT_HDR + 0x18); a.call('tex_hex8')
    a.mov_eax_mem(DT_HDR + 0x1c); a.call('tex_hex8')
    a.emit(0xc7, 0x07); a.imm32(0x646e622e)       # ".bnd"
    a.emit(0xc6, 0x47, 0x04, 0x00)
    # CreateFileA(TEX_PATH, GENERIC_READ, FILE_SHARE_READ, 0, OPEN_EXISTING, NORMAL, 0)
    a.push(0); a.push(0x80); a.push(3); a.push(0); a.push(3); a.push(0x80000000); a.push(TEX_PATH)
    a.call_mem(0x48606c)
    a.emit(0x83, 0xf8, 0xff); a.je('td_done')
    a.mov_mem_eax(DT_HANDLE)
    # ReadFile(h, DT_HDR, 32, &DT_WR, 0)
    a.push(0); a.push(DT_WR); a.push(32); a.push(DT_HDR); push_mem(DT_HANDLE)
    a.call_mem(0x486074)
    a.emit(0x85, 0xc0); a.je('td_close')
    a.emit(0x81, 0x3d); a.imm32(DT_HDR); a.imm32(0x33544253)   # cmp dword [DT_HDR], 'SBT3'
    a.jne('td_close')
    # CreateTexture(device, w_hd, h_hd, levels, 0, fmt, POOL_MANAGED=1, &TEX_NEWTEX)
    a.mov_edx_mem(TEX_DEV)
    a.push(TEX_NEWTEX); a.push(1); push_mem(DT_HDR + 0x10); a.push(0)
    push_mem(DT_HDR + 0x0c); push_mem(DT_HDR + 0x08); push_mem(DT_HDR + 0x04)
    a.emit(0x52)                                  # push edx (this)
    a.emit(0x8b, 0x02); a.emit(0xff, 0x50, 0x50)  # call [eax+0x50]
    a.emit(0x85, 0xc0); a.jl('td_close')
    a.mov_esi_mem(TEX_NEWTEX)
    # LockRect(newtex, 0, &DT_LR2, 0, 0)
    a.push(0); a.push(0); a.push(DT_LR2); a.push(0); a.emit(0x56)
    a.emit(0x8b, 0x06); a.emit(0xff, 0x50, 0x40)
    a.emit(0x85, 0xc0); a.jne('td_close')
    # pixels: rowbytes = w_hd*4; fast path if pitch == rowbytes
    a.mov_eax_mem(DT_HDR + 0x04); a.emit(0xc1, 0xe0, 2)
    a.emit(0x3b, 0x05); a.imm32(DT_LR2)           # cmp eax,[DT_LR2] (pitch)
    a.jne('td_rows')
    a.push(0); a.push(DT_WR); push_mem(DT_HDR + 0x14)
    push_mem(DT_LR2 + 4); push_mem(DT_HANDLE)
    a.call_mem(0x486074)                          # ReadFile(h, pBits, size, &wr, 0)
    a.jmp('td_unlock_new')
    a.label('td_rows')
    a.mov_eax_mem(DT_HDR + 0x04); a.emit(0xc1, 0xe0, 2)
    a.mov_mem_eax(DT_HDR + 0x18)                  # rowbytes
    a.mov_eax_mem(DT_HDR + 0x08)
    a.mov_mem_eax(DT_HDR + 0x1c)                  # rows left
    a.emit(0x8b, 0x2d); a.imm32(DT_LR2 + 4)       # ebp = dst
    a.label('td_rloop')
    a.emit(0x83, 0x3d); a.imm32(DT_HDR + 0x1c); a.emit(0x00)
    a.jle('td_unlock_new')
    a.push(0); a.push(DT_WR); push_mem(DT_HDR + 0x18); a.push(DT_ROW); push_mem(DT_HANDLE)
    a.call_mem(0x486074)                          # ReadFile(h, DT_ROW, rowbytes, &wr, 0)
    a.mov_ecx_mem(DT_HDR + 0x18); a.emit(0xc1, 0xe9, 2)   # ecx = rowbytes/4
    a.mov_edx_imm(DT_ROW)
    a.label('td_rcopy')
    a.emit(0x85, 0xc9); a.jle('td_rcopy_done')
    a.emit(0x8b, 0x02); a.emit(0x89, 0x45, 0x00)  # mov eax,[edx]; mov [ebp],eax
    a.emit(0x83, 0xc2, 4); a.emit(0x83, 0xc5, 4)
    a.emit(0x49); a.jmp('td_rcopy')
    a.label('td_rcopy_done')
    a.mov_eax_mem(DT_LR2); a.emit(0x2b, 0x05); a.imm32(DT_HDR + 0x18)
    a.emit(0x01, 0xc5)                            # add ebp, pitch-rowbytes
    a.emit(0xff, 0x0d); a.imm32(DT_HDR + 0x1c)    # dec dword [rows]
    a.jmp('td_rloop')
    a.label('td_unlock_new')
    a.push(0); a.emit(0x56); a.emit(0x8b, 0x06); a.emit(0xff, 0x50, 0x44)   # UnlockRect(newtex, 0)
    push_mem(DT_HANDLE); a.call_mem(0x48607c)     # CloseHandle
    # release old texture and store HD one
    a.mov_eax_mem(TEX_RES)
    a.emit(0x8b, 0x50, 0x04)                      # edx = old
    a.emit(0x85, 0xd2); a.je('td_store')
    a.emit(0x52); a.emit(0x8b, 0x0a); a.emit(0xff, 0x51, 0x08)   # push edx; mov ecx,[edx]; call [ecx+8] Release
    a.label('td_store')
    a.mov_eax_mem(TEX_RES)
    a.emit(0x89, 0x70, 0x04)                      # result[4] = HD texture
    a.jmp('td_done')
    a.label('td_close')
    push_mem(DT_HANDLE); a.call_mem(0x48607c)     # CloseHandle
    a.label('td_done')
    a.emit(0x61)                                  # popad
    a.emit(0xff, 0x35); a.imm32(TEX_RET)          # push [TEX_RET]
    a.emit(0xc3)                                  # ret (args were popped by original)

    # hex8: eax = dword -> 8 lowercase hex chars at [edi], edi += 8
    a.label('tex_hex8')
    a.emit(0x89, 0xc2)                            # edx = eax
    a.mov_ecx_imm(8)
    a.label('td_hex_loop')
    a.emit(0xc1, 0xc2, 4)                         # rol edx, 4
    a.emit(0x89, 0xd0)                            # eax = edx
    a.emit(0x83, 0xe0, 0x0f)                      # and eax, 15
    a.emit(0x8a, 0x80); a.imm32(TEX_HEX)          # mov al,[eax+TEX_HEX]
    a.emit(0x88, 0x07)                            # mov [edi],al
    a.emit(0x47)                                  # inc edi
    a.emit(0x49); a.jne('td_hex_loop')
    a.emit(0xc3)

    a.label('tex_stub')
    a.emit(0x55, 0x8b, 0xec, 0x83, 0xec, 0x08)    # original prologue (push ebp; mov ebp,esp; sub esp,8)
    a.jmp(TEX_CREATE_VA + 6)


def build():
    a = Asm(SEC_VA)
    build_format(a)
    build_modes(a)
    build_mouse(a)
    build_wndlist(a)
    build_listui(a)
    build_sliders(a)
    build_cursor_fix(a)
    build_hd_cutouts(a)
    build_hd_title01(a)
    build_hd_font(a)
    build_d3d_prepare(a)
    build_draw2d(a)
    build_video(a)
    build_init(a)
    build_resolve(a)
    build_draw(a)
    build_hit(a)
    build_action(a)
    build_apply(a)
    build_start(a)
    build_frame(a)
    build_loadcfg(a)
    build_writecfg(a)
    build_lf_fix(a)
    build_tex_hd(a)
    return a


def dis(code, base):
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    lines = []
    for ins in md.disasm(code, base):
        lines.append(f"{ins.address:08x}: {ins.bytes.hex():<24} {ins.mnemonic} {ins.op_str}")
    return "\n".join(lines)


if __name__ == '__main__':
    a = build()
    code = a.finish()
    print(f"code = {len(code)} bytes (section {SEC_LEN})")
    for k in ('wndhook', 'cave_init', 'cave_draw', 'cave_hit', 'cave_action', 'apply_window', 'start_hook', 'load_cfg', 'parse_int', 'write_cfg'):
        print(f"  {k:14s} {a.labels[k]:#x}")
    if len(sys.argv) > 1 and sys.argv[1] == 'dis':
        print(dis(code, SEC_VA))
