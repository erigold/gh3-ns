"""The Switch package carries the validated stock profile and opt-in motion."""

from pathlib import Path
import tomllib


def test_switch_template_contains_stock_performance_defaults():
    root = Path(__file__).resolve().parents[1]
    with (root / "switch" / "gh3.toml").open("rb") as source:
        config = tomllib.load(source)

    expected = {
        "gpu_specialize_texture_signs": True,
        "gh3_native_pipeline_prewarm_incremental": False,
        "gh3_recovery_worker_wait": True,
        "gh3_recovery_wake_one": True,
        "gh3_recovery_vblank_step": 2,
        "gh3_mixer_pcm_credits": True,
    }
    assert {key: config[key] for key in expected} == expected
    assert config.get("input_control_mode", "") in ("", "controller")
    assert not config.get("input_guitar_alt", False)
    assert not config.get("input_guitar_motion_physical", False)
    assert config["input_guitar_motion_whammy_sensitivity"] == 1.0
    assert config["input_guitar_motion_star_power_sensitivity"] == 1.0
    assert config["input_guitar_motion_physical_star_power_deg"] == 25.0
    assert config["input_guitar_motion_physical_whammy_full_deg"] == 30.0
