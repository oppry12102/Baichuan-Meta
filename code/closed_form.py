"""固定特征 + 闭式岭回归；walk-forward 只使用当时已成熟的标签。

这是研究工具，不是已验证 alpha。所有标准化统计量只由训练段拟合。
"""
from __future__ import annotations

import math
from typing import Sequence


def solve_linear_system(matrix: Sequence[Sequence[float]], vector: Sequence[float]) -> list[float]:
    """带部分主元的高斯消元；近奇异响亮报错，不静默给巨大权重。"""
    n = len(vector)
    if n == 0 or len(matrix) != n or any(len(row) != n for row in matrix):
        raise ValueError("线性系统必须是同维非空方阵")
    a = [list(map(float, row)) + [float(vector[i])] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            raise ArithmeticError("矩阵奇异或病态：请检查 alpha/特征尺度")
        a[col], a[pivot] = a[pivot], a[col]
        scale = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= scale
        for row in range(n):
            if row == col:
                continue
            factor = a[row][col]
            if factor == 0.0:
                continue
            for j in range(col, n + 1):
                a[row][j] -= factor * a[col][j]
    return [a[i][n] for i in range(n)]


def fit_ridge(features: Sequence[Sequence[float]], targets: Sequence[float], *, alpha: float = 1.0) -> dict:
    """训练集内 z 标准化 + 带未惩罚截距的岭回归闭式解。"""
    if len(features) != len(targets) or not features:
        raise ValueError("features/targets 必须等长且非空")
    if not math.isfinite(alpha) or alpha < 0:
        raise ValueError("alpha 必须是有限非负数")
    n_features = len(features[0])
    if n_features == 0 or any(len(row) != n_features for row in features):
        raise ValueError("特征列数必须一致且非零")
    for row in features:
        if any(not math.isfinite(float(x)) for x in row):
            raise ValueError("特征含非有限值")
    if any(not math.isfinite(float(y)) for y in targets):
        raise ValueError("标签含非有限值")
    n = len(features)
    means = [math.fsum(float(row[j]) for row in features) / n for j in range(n_features)]
    scales = []
    for j, mean in enumerate(means):
        variance = math.fsum((float(row[j]) - mean) ** 2 for row in features) / n
        scales.append(math.sqrt(variance) if variance > 1e-24 else 1.0)
    x = [[(float(row[j]) - means[j]) / scales[j] for j in range(n_features)] for row in features]
    # 第一列截距；ridge penalty 不惩罚截距。
    design = [[1.0] + row for row in x]
    p = n_features + 1
    gram = [[math.fsum(design[k][i] * design[k][j] for k in range(n)) for j in range(p)] for i in range(p)]
    rhs = [math.fsum(design[k][i] * float(targets[k]) for k in range(n)) for i in range(p)]
    for j in range(1, p):
        gram[j][j] += alpha
    coefficients = solve_linear_system(gram, rhs)
    # 截距分两个明确口径返回：原始 feature 坐标的 intercept，以及 z 坐标截距。
    # predict 使用 z 坐标；原始截距防止报告/外部实现把二者混为一谈。
    raw_intercept = coefficients[0] - math.fsum(
        coefficients[j + 1] * means[j] / scales[j] for j in range(n_features))
    return {"intercept": raw_intercept, "intercept_standardized": coefficients[0],
            "coefficients": coefficients[1:], "means": means, "scales": scales,
            "alpha": float(alpha), "n_train": n}


def predict_ridge(model: dict, features: Sequence[float]) -> float:
    coefs, means, scales = model["coefficients"], model["means"], model["scales"]
    if len(features) != len(coefs):
        raise ValueError("预测特征维数与模型不一致")
    if any(not math.isfinite(float(x)) for x in features):
        raise ValueError("预测特征含非有限值")
    z = [(float(x) - means[j]) / scales[j] for j, x in enumerate(features)]
    intercept = model.get("intercept_standardized")
    if intercept is None:
        raise ValueError("模型缺 intercept_standardized，不能把原始坐标截距代入 z 坐标")
    return float(intercept + math.fsum(w * x for w, x in zip(coefs, z)))


def walk_forward_ridge(samples: Sequence[dict], *, alpha: float = 1.0, min_train: int = 20,
                       train_window: int | None = None) -> list[dict]:
    """逐 asof 预测；训练标签须 label_asof < 当前 asof（严格成熟）。

    sample 必含 {asof, features, label, label_asof}。测试行 label 不进入拟合。
    不足 min_train 或特征无效时输出 NO_DECISION，不用未来标签补洞。
    """
    if min_train < 1 or (train_window is not None and train_window < min_train):
        raise ValueError("train_window 必须 >= min_train >= 1")
    ordered = sorted(samples, key=lambda row: row["asof"])
    if len({row["asof"] for row in ordered}) != len(ordered):
        raise ValueError("walk_forward_ridge 每个 asof 仅接受一行，避免重复坐标")
    out = []
    for row in ordered:
        eligible = [r for r in ordered if r["asof"] < row["asof"] and r["label_asof"] < row["asof"]]
        eligible = eligible[-train_window:] if train_window is not None else eligible
        if len(eligible) < min_train:
            out.append({"asof": row["asof"], "action": "NO_DECISION", "reason": "insufficient_mature_train",
                        "n_train": len(eligible), "prediction": None})
            continue
        try:
            model = fit_ridge([r["features"] for r in eligible], [r["label"] for r in eligible], alpha=alpha)
            prediction = predict_ridge(model, row["features"])
        except (ValueError, ArithmeticError) as exc:
            out.append({"asof": row["asof"], "action": "NO_DECISION", "reason": str(exc),
                        "n_train": len(eligible), "prediction": None})
            continue
        out.append({"asof": row["asof"], "action": "PREDICT", "n_train": len(eligible),
                    "prediction": prediction, "train_last_label_asof": max(r["label_asof"] for r in eligible)})
    return out
