from yume_v2.config import WAI_SHA256
from yume_v2.imageutil import close_enough, not_blank, solid_png
from yume_v2.metadata import embed_parameters, parameters_text, parse_parameters, read_parameters


def test_parameters_round_trip_through_the_png() -> None:
    text = parameters_text(
        positive="1girl, smile",
        negative="bad quality, worst quality, worst detail, sketch, censor",
        steps=28,
        cfg=5.5,
        seed=12345,
        width=896,
        height=1152,
        model_sha256=WAI_SHA256,
        loras=[{"name": "Momo", "sha256": "2646676879EC125B9C9B335196B62DCE9052CFDB29408F94B0E310C0F594F1A1", "versionId": 2319045, "weight": 0.8}],
    )
    png = embed_parameters(solid_png(32, 32, 12345), text)
    parsed = parse_parameters(read_parameters(png))
    assert parsed["positive"] == "1girl, smile"
    assert parsed["negative"].startswith("bad quality")
    assert parsed["steps"] == 28 and parsed["sampler"] == "Euler a"
    assert parsed["cfg"] == 5.5 and parsed["seed"] == 12345
    assert parsed["width"] == 896 and parsed["height"] == 1152
    assert parsed["clip_skip"] == 2
    assert parsed["model_hash"] == WAI_SHA256[:10].lower()
    assert "2883731" in text and "2319045" in text
    assert close_enough(png, embed_parameters(solid_png(32, 32, 12345), text))
    ok, mean, std = not_blank(solid_png(64, 64, 12345))
    assert ok, (mean, std)
