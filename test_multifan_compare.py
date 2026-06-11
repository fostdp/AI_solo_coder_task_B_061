import pytest
from datetime import datetime, timedelta
from unittest.mock import patch, MagicMock

import multifan_compare


@pytest.fixture(autouse=True)
def clear_caches():
    multifan_compare._PRECOMPUTE_CACHE.clear()
    multifan_compare._PRECOMPUTE_LAST_REFRESH.clear()
    multifan_compare._CACHE_TABLE.clear()
    yield
    multifan_compare._PRECOMPUTE_CACHE.clear()
    multifan_compare._PRECOMPUTE_LAST_REFRESH.clear()
    multifan_compare._CACHE_TABLE.clear()


class TestAggregateTurbineData:

    def test_basic_aggregation(self):
        health_data = [
            {"score": 90}, {"score": 80}, {"score": 70},
        ]
        sensor_data = [
            {"viscosity": 280, "acid_value": 1.0, "ferromagnetic_particles": 20},
            {"viscosity": 270, "acid_value": 1.2, "ferromagnetic_particles": 25},
        ]
        result = multifan_compare._aggregate_turbine_data("T001", health_data, sensor_data)
        assert result["avg_health_score"] == 80.0
        assert result["min_health_score"] == 70.0
        assert result["max_health_score"] == 90.0
        assert result["latest_health_score"] == 70.0
        assert result["avg_viscosity"] == 275.0
        assert result["avg_acid_value"] == 1.1
        assert result["avg_ferromagnetic_particles"] == 22.5

    def test_empty_data(self):
        result = multifan_compare._aggregate_turbine_data("T001", [], [])
        assert result["avg_health_score"] == 100.0
        assert result["health_data_points"] == 0
        assert result["sensor_data_points"] == 0
        assert result["avg_viscosity"] is None

    def test_partial_sensor_data(self):
        health_data = [{"score": 95}]
        sensor_data = [
            {"viscosity": 280, "acid_value": None, "ferromagnetic_particles": 20},
        ]
        result = multifan_compare._aggregate_turbine_data("T001", health_data, sensor_data)
        assert result["avg_viscosity"] == 280.0
        assert result["avg_acid_value"] is None

    def test_score_none_ignored(self):
        health_data = [{"score": 90}, {"score": None}, {"score": 70}]
        result = multifan_compare._aggregate_turbine_data("T001", health_data, [])
        assert result["avg_health_score"] == 80.0
        assert result["health_data_points"] == 2


class TestRefreshTurbineCache:

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_caches_turbine_data(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "2mw_standard"
        mock_influx.query_health_history.return_value = [{"score": 85}]
        mock_influx.query_sensor_history.return_value = [{"viscosity": 280}]

        result = multifan_compare._refresh_turbine_cache("T001", 7)
        assert result["turbine_id"] == "T001"
        assert result["model"] == "2mw_standard"
        assert result["install_year"] == 2020
        assert result["aggregated"]["avg_health_score"] == 85.0

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_cache_hit_avoids_query(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = []
        mock_influx.query_sensor_history.return_value = []

        multifan_compare._refresh_turbine_cache("T002", 7)
        call_count_1 = mock_influx.query_health_history.call_count

        multifan_compare._refresh_turbine_cache("T002", 7)
        call_count_2 = mock_influx.query_health_history.call_count
        assert call_count_2 == call_count_1


class TestCompareTurbines:

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_compare_two_turbines(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = [{"viscosity": 280}]

        result = multifan_compare.compare_turbines(["T001", "T002"], 7)
        assert len(result["turbines"]) == 2
        assert result["days"] == 7
        for t in result["turbines"]:
            assert "aggregated" in t
            assert "health_history" in t
            assert "sensor_history" in t

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_compare_max_20_turbines(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = []
        mock_influx.query_sensor_history.return_value = []

        ids = [f"T{i:03d}" for i in range(1, 30)]
        result = multifan_compare.compare_turbines(ids, 7)
        assert len(result["turbines"]) == 20

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_compare_empty_list(self, mock_config, mock_influx):
        result = multifan_compare.compare_turbines([], 7)
        assert result["turbines"] == []


class TestGetGroupedStats:

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_group_by_model(self, mock_config, mock_influx):
        def mock_metadata(tid):
            return {"install_year": 2020, "operating_hours": 20000}

        def mock_model(tid):
            if tid == "T001":
                return "2mw_standard"
            return "3mw_offshore"

        mock_config.get_turbine_metadata.side_effect = mock_metadata
        mock_config.get_turbine_model.side_effect = mock_model
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = []

        result = multifan_compare.get_grouped_stats(["T001", "T002"], "model", 7)
        assert "groups" in result
        assert "2mw_standard" in result["groups"]
        assert "3mw_offshore" in result["groups"]

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_group_by_status(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.side_effect = [
            [{"score": 95}], [{"score": 55}],
        ]
        mock_influx.query_sensor_history.return_value = []

        result = multifan_compare.get_grouped_stats(["T001", "T002"], "status", 7)
        assert "healthy" in result["groups"] or "warning" in result["groups"]

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_group_by_install_year(self, mock_config, mock_influx):
        def mock_metadata(tid):
            if tid == "T001":
                return {"install_year": 2019, "operating_hours": 30000}
            return {"install_year": 2021, "operating_hours": 15000}

        mock_config.get_turbine_metadata.side_effect = mock_metadata
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = []

        result = multifan_compare.get_grouped_stats(["T001", "T002"], "install_year", 7)
        assert "2019" in result["groups"]
        assert "2021" in result["groups"]

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_group_by_operating_hours(self, mock_config, mock_influx):
        def mock_metadata(tid):
            if tid == "T001":
                return {"install_year": 2020, "operating_hours": 15000}
            return {"install_year": 2020, "operating_hours": 35000}

        mock_config.get_turbine_metadata.side_effect = mock_metadata
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = []

        result = multifan_compare.get_grouped_stats(["T001", "T002"], "operating_hours", 7)
        assert "0-20k" in result["groups"]
        assert "30k+" in result["groups"]

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_group_by_none(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = []

        result = multifan_compare.get_grouped_stats(["T001"], "none", 7)
        assert "all" in result["groups"]


class TestRefreshCacheTable:

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_refresh_populates_table(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = [{"viscosity": 280}]

        result = multifan_compare.refresh_cache_table(["T001"], 7)
        assert "T001" in result
        assert result["T001"]["aggregated"]["avg_health_score"] == 90.0

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_refresh_default_all_turbines(self, mock_config, mock_influx):
        mock_config.NUM_TURBINES.return_value = 3
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = []

        result = multifan_compare.refresh_cache_table(None, 7)
        assert len(result) == 3


class TestInvalidateCache:

    @patch("multifan_compare.influx_service")
    @patch("multifan_compare.config")
    def test_invalidate_specific_turbine(self, mock_config, mock_influx):
        mock_config.get_turbine_metadata.return_value = {"install_year": 2020, "operating_hours": 20000}
        mock_config.get_turbine_model.return_value = "default"
        mock_influx.query_health_history.return_value = [{"score": 90}]
        mock_influx.query_sensor_history.return_value = []

        multifan_compare._refresh_turbine_cache("T001", 7)
        multifan_compare._refresh_turbine_cache("T002", 7)
        assert "T001_7" in multifan_compare._PRECOMPUTE_CACHE
        assert "T002_7" in multifan_compare._PRECOMPUTE_CACHE

        multifan_compare.invalidate_cache("T001")
        assert "T001_7" not in multifan_compare._PRECOMPUTE_CACHE
        assert "T002_7" in multifan_compare._PRECOMPUTE_CACHE

    def test_invalidate_all(self):
        multifan_compare._PRECOMPUTE_CACHE["T001_7"] = {"test": True}
        multifan_compare._PRECOMPUTE_CACHE["T002_7"] = {"test": True}
        multifan_compare.invalidate_cache()
        assert len(multifan_compare._PRECOMPUTE_CACHE) == 0
