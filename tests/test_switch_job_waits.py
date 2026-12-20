"""Check the Switch-only postprocessing of the supported guest translation."""
import importlib.util
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / 'tools/prepare_switch_job_waits.py'


def helper():
    spec = importlib.util.spec_from_file_location('prepare_switch_job_waits', SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_only_the_named_guest_body_is_changed():
    original = 'DEFINE_REX_FUNC(sub_11111111) {\n\tcall();\n}\nDEFINE_REX_FUNC(sub_22222222) {\n\tcall();\n}\n'
    transformed = helper().edit_function(original, '11111111', [(r'\tcall\(\);', '\twait();', 1)])
    assert transformed == original.replace('call();', 'wait();', 1)


def test_unknown_anchor_fails_before_emitting_changed_source():
    original = 'DEFINE_REX_FUNC(__imp__sub_11111111) {\n\tcall();\n}\n'
    with pytest.raises(ValueError, match='11111111'):
        helper().edit_function(original, '11111111', [('missing', 'replacement', 1)])


def test_worker_wait_takes_ticket_before_unlock_and_parks_after():
    translated = (
        'DEFINE_REX_FUNC(sub_823ECA20) {\n\tREX_FUNC_PROLOGUE();\n'
        'loc_823ECACC:\n\tctx.lr = 0x823ECAD0;\n\tsub_822F12F8(ctx, base);\n}\n'
        'DEFINE_REX_FUNC(sub_00000001) {\n\tsub_822F12F8(ctx, base);\n}\n'
    )
    tool = helper()
    assert 59 in tool.UNITS
    transformed = tool.edit_function(translated, *tool.UNITS[59])
    ticket = transformed.index('sleep_on_publish ? gh3::jobs::QueueTicket()')
    unlock = transformed.index('sub_822F12F8(ctx, base)')
    park = transformed.index('if (sleep_on_publish) gh3::jobs::WaitForQueue(ticket)')
    assert ticket < unlock < park
    assert transformed.endswith(translated[translated.index('DEFINE_REX_FUNC(sub_00000001)'):])


def test_vblank_step_override_and_deferred_idle_pump():
    source = (
        'DEFINE_REX_FUNC(sub_822BF0F8) {\n\tREX_FUNC_PROLOGUE();\n'
        '\tctx.lr = 0x822BF118;\n\tsub_82193258(ctx, base);\n'
        'loc_822BF134:\n'
        '\t// lis r11,-32113\n\tctx.r11.s64 = -2104557568;\n'
        '\t// addi r31,r11,-2592\n\tctx.r31.s64 = ctx.r11.s64 + -2592;\n'
        '\t// bl 0x8214cdd0\n\tctx.lr = 0x822BF140;\n\tsub_8214CDD0(ctx, base);\n'
        '\t// mr r4,r31\n\tctx.r4.u64 = ctx.r31.u64;\n'
        '\t// bl 0x822ca1b8\n\tctx.lr = 0x822BF148;\n\tsub_822CA1B8(ctx, base);\n'
        '\t// cmpldi cr6,r10,2\n\tcr6.compare<uint64_t>(ctx.r10.u64, 2, xer);\n'
        '\tcr6.compare<int32_t>(ctx.r11.s32, 0, xer);\n'
        '\t// beq cr6,0x822bf1a8\n'
        '\tif (cr6.eq) goto loc_822BF1A8;\n'
        'loc_822BF1A8:\n'
        '\t// lwz r11,24(r28)\n\tctx.r11.u64 = REX_LOAD_U32(ctx.r28.u32 + 24);\n'
        '\t// lwz r10,20(r28)\n\tctx.r10.u64 = REX_LOAD_U32(ctx.r28.u32 + 20);\n'
        '\t// cmplw cr6,r11,r10\n\tcr6.compare<uint32_t>(ctx.r11.u32, ctx.r10.u32, xer);\n'
        '\t// beq cr6,0x822bf1a8\n\tif (cr6.eq) goto loc_822BF1A8;\n}\n'
    )
    tool = helper()
    assert 80 in tool.UNITS
    assert 100 in tool.UNITS
    transformed = tool.edit_function(source, *tool.UNITS[100])
    assert 'if (vblank_step && vblank_step <= 2 && ctx.r3.u32 == 1)' in transformed
    assert 'if (!defer_idle_pump) {' in transformed
    assert 'if (gh3::jobs::VblankSignedClampEnabled()) {' in transformed
    assert 'cr6.compare<int64_t>(ctx.r10.s64, 2, xer);' in transformed
    assert 'if (cr6.eq) goto loc_822BF1A8_pump;' in transformed
    assert 'loc_822BF1A8_pump:\n  if (defer_idle_pump) {' in transformed
    assert 'gh3::jobs::WaitForRenderGen(rg_ticket);' in transformed

    notify_src = 'DEFINE_REX_FUNC(sub_822BF210) {\n\tREX_STORE_U32(ctx.r31.u32 + 20, ctx.r11.u32);\n}\n'
    notify_out = tool.edit_function(notify_src, *tool.UNITS[80])
    assert 'gh3::jobs::ReleaseU32BE(' in notify_out
    assert 'gh3::jobs::NotifyRenderGen();' in notify_out
