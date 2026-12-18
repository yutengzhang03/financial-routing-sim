"""User feedback for the interactive replay. The API accepts percentage points."""

RATE_FIELDS = ("regenerate", "tuned", "local", "refined")
DEFAULT_TARGET = 94
DEFAULT_PERCENT = 3


def defaults():
    return {
        "regenerate": DEFAULT_PERCENT,
        "tuned": True,
        "local": True,
        "refined": True,
    }


def rates(params):
    value = params.get("regenerate", DEFAULT_PERCENT)
    if type(value) is not int or not 0 <= value <= 10:
        raise ValueError("重新生成概率须为 0 至 10 的整数百分比")
    flags = {k: params.get(k, True) for k in ("tuned", "local")}
    flags["refined"] = params.get("refined", "tuned" not in params)
    if flags["refined"] and not flags["tuned"]:
        raise ValueError("解题率假设不一致")
    if not all(type(flag) is bool for flag in flags.values()):
        raise ValueError("请选择解题率假设和门槛口径")
    return {"regenerate": value / 100, **flags}


def replay_settings(params):
    """Use the same warm-up and profile validation for both W2 engines."""
    profile = rates(params)
    warmup = params.get("warmup", 0)
    optimized = params.get("optimized", False)
    if type(warmup) is not int or warmup not in (0, 180, 300) or type(optimized) is not bool:
        raise ValueError("预热或思考预算参数不正确")
    if optimized and not profile["refined"]:
        raise ValueError("高档优化需启用微调模型")
    return warmup, dict(profile, optimized=optimized)
