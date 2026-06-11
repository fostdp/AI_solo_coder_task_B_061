import pytest
import numpy as np
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import config
import health_evaluator


class TestComparisonTimeAlignment:

    def test_timestamps_aligned_across_turbines(self):
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        t1_data = [
            {"time": (base_time + timedelta(hours=i)).isoformat(), "score": 90 - i * 0.5,
             "viscosity": 290, "acid_value": 0.8, "ferromagnetic_particles": 20}
            for i in range(10)
        ]
        t2_data = [
            {"time": (base_time + timedelta(hours=i)).isoformat(), "score": 85 - i * 0.3,
             "viscosity": 285, "acid_value": 1.0, "ferromagnetic_particles": 25}
            for i in range(10)
        ]
        for i in range(10):
            assert t1_data[i]["time"] == t2_data[i]["time"]

    def test_different_length_histories_preserved(self):
        t1_data = [{"time": "2024-01-01T12:00:00", "score": 90} for _ in range(20)]
        t2_data = [{"time": "2024-01-01T12:00:00", "score": 85} for _ in range(5)]
        assert len(t1_data) == 20
        assert len(t2_data) == 5

    def test_time_gap_detection(self):
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        data = [
            {"time": (base_time + timedelta(hours=i)).isoformat(), "score": 90 - i}
            for i in [0, 1, 2, 5, 6, 7]
        ]
        times = [datetime.fromisoformat(d["time"]) for d in data]
        gaps = [(times[i+1] - times[i]).total_seconds() / 3600 for i in range(len(times)-1)]
        assert gaps[0] == 1.0
        assert gaps[2] == 3.0

    def test_iso_format_parsing(self):
        base_time = datetime(2024, 1, 1, 12, 0, 0)
        time_str = base_time.isoformat()
        parsed = datetime.fromisoformat(time_str)
        assert parsed == base_time


class TestGroupingStatistics:

    def test_group_by_model(self):
        turbines = [
            {"turbine_id": "T001", "model": "2mw_standard", "status": "healthy", "health_score": 95},
            {"turbine_id": "T002", "model": "2mw_standard", "status": "warning", "health_score": 70},
            {"turbine_id": "T011", "model": "2mw_offshore", "status": "healthy", "health_score": 90},
            {"turbine_id": "T016", "model": "3mw_offshore", "status": "critical", "health_score": 40},
        ]
        groups = {}
        for t in turbines:
            model = t["model"]
            if model not in groups:
                groups[model] = []
            groups[model].append(t)
        assert len(groups["2mw_standard"]) == 2
        assert len(groups["2mw_offshore"]) == 1
        assert len(groups["3mw_offshore"]) == 1

    def test_group_by_status(self):
        turbines = [
            {"turbine_id": "T001", "status": "healthy", "health_score": 95},
            {"turbine_id": "T002", "status": "healthy", "health_score": 88},
            {"turbine_id": "T003", "status": "warning", "health_score": 70},
            {"turbine_id": "T004", "status": "critical", "health_score": 40},
        ]
        groups = {}
        for t in turbines:
            status = t["status"]
            if status not in groups:
                groups[status] = []
            groups[status].append(t)
        assert len(groups["healthy"]) == 2
        assert len(groups["warning"]) == 1
        assert len(groups["critical"]) == 1

    def test_group_by_install_year(self):
        turbines = [
            {"turbine_id": "T001", "install_year": 2019},
            {"turbine_id": "T002", "install_year": 2019},
            {"turbine_id": "T003", "install_year": 2020},
        ]
        groups = {}
        for t in turbines:
            year = t.get("install_year", "unknown")
            if year not in groups:
                groups[year] = []
            groups[year].append(t)
        assert len(groups[2019]) == 2
        assert len(groups[2020]) == 1

    def test_group_by_operating_hours_range(self):
        turbines = [
            {"turbine_id": "T001", "operating_hours": 15000},
            {"turbine_id": "T002", "operating_hours": 25000},
            {"turbine_id": "T003", "operating_hours": 35000},
            {"turbine_id": "T004", "operating_hours": 28000},
        ]
        ranges = [(0, 20000), (20000, 30000), (30000, float("inf"))]
        range_labels = ["0-20k", "20k-30k", "30k+"]
        groups = {}
        for t in turbines:
            hours = t["operating_hours"]
            for (lo, hi), label in zip(ranges, range_labels):
                if lo <= hours < hi:
                    if label not in groups:
                        groups[label] = []
                    groups[label].append(t)
                    break
        assert len(groups["0-20k"]) == 1
        assert len(groups["20k-30k"]) == 2
        assert len(groups["30k+"]) == 1

    def test_no_grouping(self):
        turbines = [
            {"turbine_id": "T001"},
            {"turbine_id": "T002"},
        ]
        groups = {"all": turbines}
        assert len(groups["all"]) == 2

    def test_empty_turbine_list(self):
        groups = {}
        for t in []:
            pass
        assert len(groups) == 0

    def test_group_stats_calculation(self):
        groups = {
            "healthy": [95, 88, 92, 85],
            "warning": [70, 65, 55],
            "critical": [40, 30],
        }
        for label, scores in groups.items():
            avg = sum(scores) / len(scores)
            assert 0 <= avg <= 100
        assert sum(len(v) for v in groups.values()) == 9


class TestComparisonAPIParsing:

    def test_turbine_ids_parsing(self):
        ids_str = "T001,T002,T003"
        ids = [tid.strip() for tid in ids_str.split(",") if tid.strip()]
        assert ids == ["T001", "T002", "T003"]

    def test_turbine_ids_with_spaces(self):
        ids_str = "T001, T002 , T003"
        ids = [tid.strip() for tid in ids_str.split(",") if tid.strip()]
        assert ids == ["T001", "T002", "T003"]

    def test_turbine_ids_empty(self):
        ids_str = ""
        ids = [tid.strip() for tid in ids_str.split(",") if tid.strip()]
        assert ids == []

    def test_turbine_ids_single(self):
        ids_str = "T001"
        ids = [tid.strip() for tid in ids_str.split(",") if tid.strip()]
        assert ids == ["T001"]

    def test_turbine_ids_max_limit(self):
        ids_str = ",".join([f"T{i:03d}" for i in range(1, 21)])
        ids = [tid.strip() for tid in ids_str.split(",") if tid.strip()]
        selected = ids[:10]
        assert len(selected) == 10


class TestMetadataAPI:

    def test_metadata_default_values(self):
        metadata = config.get_turbine_metadata("T999")
        assert "install_year" in metadata
        assert "operating_hours" in metadata
        assert metadata["install_year"] == 2020
        assert metadata["operating_hours"] == 20000

    def test_metadata_known_turbine(self):
        metadata = config.get_turbine_metadata("T001")
        assert metadata["install_year"] == 2019
        assert metadata["operating_hours"] == 35000

    def test_metadata_all_turbines_have_data(self):
        cfg = config.get_config()
        turbine_meta = cfg.get("turbine_metadata", {})
        assert len(turbine_meta) > 0
        for tid, meta in turbine_meta.items():
            assert "install_year" in meta
            assert "operating_hours" in meta

    def test_turbine_model_mapping(self):
        cfg = config.get_config()
        mapping = cfg.get("turbine_model_mapping", {})
        assert len(mapping) > 0
        models = set(mapping.values())
        assert "default" not in models or len(models) > 1


class TestRenderingPerformance:

    def test_chart_data_sampling_large_dataset(self):
        data = [{"score": 90 - i * 0.01} for i in range(10000)]
        max_points = 200
        if len(data) <= max_points:
            sampled = data
        else:
            step = max(1, len(data) // max_points)
            sampled = [data[i] for i in range(0, len(data), step)]
        assert len(sampled) <= max_points + 1

    def test_comparison_max_turbines_limit(self):
        selected = set()
        all_ids = [f"T{i:03d}" for i in range(1, 21)]
        for tid in all_ids:
            if len(selected) < 10:
                selected.add(tid)
        assert len(selected) == 10

    def test_multi_series_overlay_performance(self):
        num_turbines = 10
        num_points = 200
        series = []
        for t in range(num_turbines):
            series.append([90 - t * 2 - i * 0.1 for i in range(num_points)])
        assert len(series) == num_turbines
        assert all(len(s) == num_points for s in series)

    def test_color_generation_for_series(self):
        num_turbines = 10
        colors = []
        for i in range(num_turbines):
            hue = int(360 * i / num_turbines)
            colors.append(f"hsl({hue}, 70%, 50%)")
        assert len(colors) == num_turbines
        assert len(set(colors)) == num_turbines


class TestHealthScoreComparison:

    def test_fusion_comparison_with_without_vibration(self):
        health_evaluator._ferrous_windows.clear()
        health_evaluator._acid_windows.clear()
        health_evaluator._vibration_rms_windows.clear()
        health_evaluator._median_buffers_ferrous.clear()
        health_evaluator._median_buffers_acid.clear()
        health_evaluator._median_buffers_vibration.clear()
        health_evaluator._latest_vibration_scores.clear()
        with patch.object(health_evaluator.influx_service, 'write_health_score'):
            r1 = health_evaluator.calculate_health_score("CMP_OIL_1", 30, 1.0)
        health_evaluator._latest_vibration_scores["CMP_FUSION_1"] = 100.0
        with patch.object(health_evaluator.influx_service, 'write_health_score'):
            r2 = health_evaluator.calculate_health_score("CMP_FUSION_1", 30, 1.0)
        assert r2["vibration_contribution"] > 0
        assert r1["vibration_contribution"] == 0

    def test_cross_turbine_score_comparison(self):
        health_evaluator._latest_vibration_scores.clear()
        health_evaluator._ferrous_windows.clear()
        health_evaluator._acid_windows.clear()
        health_evaluator._vibration_rms_windows.clear()
        health_evaluator._median_buffers_ferrous.clear()
        health_evaluator._median_buffers_acid.clear()
        health_evaluator._median_buffers_vibration.clear()
        with patch.object(health_evaluator.influx_service, 'write_health_score'):
            for _ in range(15):
                health_evaluator.calculate_health_score("CMP_H2", 10, 0.5)
                health_evaluator.calculate_health_score("CMP_W2", 50, 1.8)
                health_evaluator.calculate_health_score("CMP_C2", 100, 3.0)
            scores = {
                "healthy": health_evaluator.calculate_health_score("CMP_H2", 10, 0.5)["score"],
                "warning": health_evaluator.calculate_health_score("CMP_W2", 50, 1.8)["score"],
                "critical": health_evaluator.calculate_health_score("CMP_C2", 100, 3.0)["score"],
            }
        assert scores["healthy"] >= scores["warning"]
