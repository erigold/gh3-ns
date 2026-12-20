#!/usr/bin/env python3
"""Encaixa as esperas do Switch na tradução local do dump suportado."""
import argparse
from pathlib import Path
import re


def edit_function(source, address, edits):
    signature = re.compile(rf'^DEFINE_REX_FUNC\((?:__imp__)?sub_{address}\)\s*\{{', re.M)
    starts = list(signature.finditer(source))
    if len(starts) != 1:
        raise ValueError(f'Função {address}: esperava uma definição')
    start = starts[0].start()
    end = source.find('\nDEFINE_REX_FUNC(', starts[0].end())
    if end == -1:
        end = len(source)
    body = source[start:end]
    for pattern, replacement, expected in edits:
        body, count = re.subn(pattern, replacement, body)
        if count != expected:
            raise ValueError(f'Função {address}: referência {pattern!r} aparece {count} vezes, esperava {expected}')
    return source[:start] + body + source[end:]


def literal(old, new, expected=1):
    return re.escape(old), new, expected


def call_at(ret, callee):
    return rf'(\tctx\.lr = 0x{ret};\n\t(?:__imp__)?sub_{callee}\(ctx, base\);)'


PROLOGUE = '\tREX_FUNC_PROLOGUE();'
UNITS = {
    53: ('82146DC8', [literal(PROLOGUE, PROLOGUE + '''
  gh3::jobs::Scope scope(gh3::jobs::pre_vblank, ctx.lr == 0x82155094 || ctx.lr == 0x821550CC);''')]),
    75: ('822BDDE0', [
        literal(PROLOGUE, PROLOGUE + '''
  const bool capture = gh3::jobs::pre_vblank && ctx.lr == 0x82146DF8;'''),
        literal('\tctx.lr = 0x822BDEBC;\n\tREX_CALL_INDIRECT_FUNC(ctr.u32);', '''\tctx.lr = 0x822BDEBC;
  {
    gh3::jobs::Scope outer(gh3::jobs::pre_vblank, false);
    gh3::jobs::Scope callback(gh3::jobs::pre_vblank_callback, capture && ctr.u32 == 0x821681D8);
    REX_CALL_INDIRECT_FUNC(ctr.u32);
  }'''),
    ]),
    72: ('82168618', [(call_at('82168648', '822904F8'), r'''  {
    gh3::jobs::Scope render(gh3::jobs::pre_vblank_render, gh3::jobs::pre_vblank_callback);
\1
  }''', 1)]),
    125: ('82190258', [
        literal(PROLOGUE, PROLOGUE + '''
  const bool wait_for_jobs = ctx.lr == 0x8219101C && gh3::jobs::pre_vblank_render;
  gh3::jobs::MainSweep sweep;
  uint32_t ticket = 0;'''),
        literal('loc_821902D0:', '''loc_821902D0:
  if (wait_for_jobs) {
    ticket = gh3::jobs::CompletionTicket();
    sweep.Start(ctx.r24.u32);
  }'''),
        literal('\tctx.r11.u64 = REX_LOAD_U8(ctx.r11.u32 + 13);', '''  {
    const uint32_t predecessor = ctx.r11.u32;
    ctx.r11.u64 = gh3::jobs::Acquire(reinterpret_cast<uint8_t*>(REX_RAW_ADDR(predecessor + 13)));
    if (wait_for_jobs && ctx.r11.u8 == 0) sweep.Observe(REX_LOAD_U8(predecessor + 12));
  }''', 2),
        literal('\tif (cr6.gt) goto loc_821902D0;', '''  if (cr6.gt) {
    if (wait_for_jobs && sweep.Stalled(ctx.r24.u32)) gh3::jobs::WaitForCompletion(ticket);
    goto loc_821902D0;
  }'''),
    ]),
    117: ('8218F1E0', [literal('\tREX_STORE_U8(ctx.r31.u32 + 13, ctx.r10.u8);', '''
  gh3::jobs::Release(reinterpret_cast<uint8_t*>(REX_RAW_ADDR(ctx.r31.u32 + 13)), ctx.r10.u8);
  gh3::jobs::NotifyCompletion();''')]),
    59: ('823ECA20', [
        literal(PROLOGUE, PROLOGUE + '\n  const bool worker_wait = gh3::jobs::WorkerWaitEnabled();'),
        literal('loc_823ECACC:', '''loc_823ECACC:
  {
    const bool sleep_on_publish = worker_wait && ctx.r23.u32 == 0 && ctx.r24.s32 == -1 &&
        REX_LOAD_U32(ctx.r30.u32 + 24) == 0 &&
        REX_LOAD_U32(ctx.r31.u32 + 40) == UINT32_MAX &&
        REX_LOAD_U32(ctx.r31.u32 + 44) == UINT32_MAX &&
        REX_LOAD_U32(ctx.r31.u32 + 48) == UINT32_MAX &&
        REX_LOAD_U32(ctx.r31.u32 + 12) != REX_LOAD_U32(ctx.r31.u32 + 36);
    const uint32_t ticket = sleep_on_publish ? gh3::jobs::QueueTicket() : 0;'''),
        (call_at('823ECAD0', '822F12F8'), r'''\1
    if (sleep_on_publish) gh3::jobs::WaitForQueue(ticket);
  }''', 1),
    ]),
    67: ('823EC710', [
        literal(PROLOGUE, PROLOGUE + '\n  uint32_t ticket = gh3::jobs::QueueTicket();'),
        (call_at('823EC754', '82137CA8'), '''\tctx.lr = 0x823EC754;
  gh3::jobs::WaitForQueue(ticket);
  ticket = gh3::jobs::QueueTicket();''', 1),
    ]),
    36: ('822F1680', [(call_at('822F1764', '823144F8'), '''\tctx.lr = 0x822F1764;
  gh3::jobs::NotifyQueue();''', 1)]),
    116: ('82314440', [(call_at('82314464', '824B0068'), r'''\1
  gh3::jobs::NotifyQueue();''', 1)]),
    80: ('822BF210', [
        literal('\tREX_STORE_U32(ctx.r31.u32 + 20, ctx.r11.u32);', '''
  gh3::jobs::ReleaseU32BE(reinterpret_cast<uint32_t*>(REX_RAW_ADDR(ctx.r31.u32 + 20)), ctx.r11.u32);
  gh3::jobs::NotifyRenderGen();'''),
    ]),
    100: ('822BF0F8', [
        literal(PROLOGUE, PROLOGUE + '''
  const uint32_t vblank_step = gh3::jobs::VblankStepOverride();
  const bool defer_idle_pump = gh3::jobs::DeferIdlePumpEnabled();'''),
        (call_at('822BF118', '82193258'), r'''\1
  if (vblank_step && vblank_step <= 2 && ctx.r3.u32 == 1) {
    ctx.r3.u64 = vblank_step;
  }''', 1),
        literal('''loc_822BF134:
\t// lis r11,-32113
\tctx.r11.s64 = -2104557568;
\t// addi r31,r11,-2592
\tctx.r31.s64 = ctx.r11.s64 + -2592;
\t// bl 0x8214cdd0
\tctx.lr = 0x822BF140;
\tsub_8214CDD0(ctx, base);
\t// mr r4,r31
\tctx.r4.u64 = ctx.r31.u64;
\t// bl 0x822ca1b8
\tctx.lr = 0x822BF148;
\tsub_822CA1B8(ctx, base);''', '''loc_822BF134:
  if (!defer_idle_pump) {
\t// lis r11,-32113
\tctx.r11.s64 = -2104557568;
\t// addi r31,r11,-2592
\tctx.r31.s64 = ctx.r11.s64 + -2592;
\t// bl 0x8214cdd0
\tctx.lr = 0x822BF140;
\tsub_8214CDD0(ctx, base);
\t// mr r4,r31
\tctx.r4.u64 = ctx.r31.u64;
\t// bl 0x822ca1b8
\tctx.lr = 0x822BF148;
\tsub_822CA1B8(ctx, base);
  }'''),
        literal('''\t// cmpldi cr6,r10,2
\tcr6.compare<uint64_t>(ctx.r10.u64, 2, xer);''', '''\t// cmpldi cr6,r10,2 (D6: signed check avoids 2-vblank penalty on cur > tgt underflow)
  if (gh3::jobs::VblankSignedClampEnabled()) {
    cr6.compare<int64_t>(ctx.r10.s64, 2, xer);
  } else {
    cr6.compare<uint64_t>(ctx.r10.u64, 2, xer);
  }'''),
        literal('''\tcr6.compare<int32_t>(ctx.r11.s32, 0, xer);
\t// beq cr6,0x822bf1a8
\tif (cr6.eq) goto loc_822BF1A8;''', '''\tcr6.compare<int32_t>(ctx.r11.s32, 0, xer);
\t// beq cr6,0x822bf1a8
\tif (cr6.eq) goto loc_822BF1A8_pump;'''),
        literal('''loc_822BF1A8:
\t// lwz r11,24(r28)
\tctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + 24);
\t// lwz r10,20(r28)
\tctx.r10.u64 = REX_LOAD_U32(ctx.r28.u32 + 20);
\t// cmplw cr6,r11,r10
\tcr6.compare<uint32_t>(ctx.r11.u32, ctx.r10.u32, xer);
\t// beq cr6,0x822bf1a8
\tif (cr6.eq) goto loc_822BF1A8;''', '''loc_822BF1A8_pump:
  if (defer_idle_pump) {
\tctx.r11.s64 = -2104557568;
\tctx.r31.s64 = ctx.r11.s64 + -2592;
\tctx.lr = 0x822BF140;
\tsub_8214CDD0(ctx, base);
\tctx.r4.u64 = ctx.r31.u64;
\tctx.lr = 0x822BF148;
\tsub_822CA1B8(ctx, base);
  }
loc_822BF1A8:
  {
    const uint32_t rg_ticket = gh3::jobs::RenderGenTicket();
    ctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + 24);
    ctx.r10.u64 = gh3::jobs::AcquireU32BE(reinterpret_cast<uint32_t*>(REX_RAW_ADDR(ctx.r28.u32 + 20)));
    cr6.compare<uint32_t>(ctx.r11.u32, ctx.r10.u32, xer);
    if (cr6.eq) {
      gh3::jobs::WaitForRenderGen(rg_ticket);
      goto loc_822BF1A8;
    }
  }'''),
    ]),
}


def prepare(source_dir, output_dir):
    replacements = {}
    for unit, (address, edits) in UNITS.items():
        name = f'gh3_recomp.{unit}.cpp'
        source = (source_dir / name).read_text()
        replacements[name] = '#include "switch_job_waits.h"\n' + edit_function(source, address, edits)
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, source in replacements.items():
        temporary = output_dir / (name + '.tmp')
        temporary.write_text(source)
        temporary.replace(output_dir / name)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_dir', type=Path)
    parser.add_argument('output_dir', type=Path)
    options = parser.parse_args()
    if options.source_dir.resolve() == options.output_dir.resolve():
        parser.error('use uma pasta separada para as unidades do Switch')
    prepare(options.source_dir, options.output_dir)
