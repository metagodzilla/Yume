import os

os.environ.setdefault("YUME_SPEC_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "spec"))

from yume_v2.prompts import assemble_positive, check_lora_count
from yume_v2.workflow import build_workflow


def test_prompt_order_puts_quality_last() -> None:
    text = assemble_positive("1girl", "school uniform", "cherry blossoms", ["momo"], "masterpiece, best quality, amazing quality")
    assert text == "1girl, school uniform, cherry blossoms, momo, masterpiece, best quality, amazing quality"


def test_zero_loras_wire_the_checkpoint_directly() -> None:
    graph = build_workflow(
        checkpoint_file="2883731_f116b0c78ff4_WAI.safetensors",
        positive="1girl",
        negative="bad quality",
        seed=12345,
        steps=28,
        cfg=5.5,
        width=896,
        height=1152,
    )
    assert "10" not in graph
    assert graph["1"]["inputs"]["ckpt_name"] == "2883731_f116b0c78ff4_WAI.safetensors"
    assert graph["2"]["inputs"]["stop_at_clip_layer"] == -2
    assert graph["3"]["inputs"]["clip"] == ["2", 0]
    assert graph["6"]["inputs"]["model"] == ["1", 0]
    assert graph["6"]["inputs"]["sampler_name"] == "euler_ancestral"
    assert graph["6"]["inputs"]["scheduler"] == "normal"


def test_loras_chain_after_clip_skip_and_cap_at_ten() -> None:
    loras = [{"filename": f"lora{i}.safetensors", "weight": 0.8} for i in range(2)]
    graph = build_workflow(
        checkpoint_file="ckpt.safetensors",
        positive="1girl",
        negative="bad",
        seed=1,
        steps=28,
        cfg=5.5,
        width=896,
        height=1152,
        loras=loras,
    )
    assert graph["10"]["inputs"]["clip"] == ["2", 0]
    assert graph["10"]["inputs"]["model"] == ["1", 0]
    assert graph["11"]["inputs"]["model"] == ["10", 0]
    assert graph["11"]["inputs"]["clip"] == ["10", 1]
    assert graph["6"]["inputs"]["model"] == ["11", 0]
    assert graph["3"]["inputs"]["clip"] == ["11", 1]
    try:
        check_lora_count(11)
    except ValueError as exc:
        assert "10" in str(exc)
    else:
        raise AssertionError("an eleventh LoRA was accepted")
