import yaml
import os
from typing import Dict, Any

class ConfigLoader:
    _instance = None
    _models_config: Dict[str, Any] = None
    _fan_mapping: Dict[str, str] = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._load_config()
        return cls._instance
    
    @classmethod
    def _load_config(cls):
        config_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "models.yaml"
        )
        
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
        
        cls._models_config = config.get("gearbox_models", {})
        cls._fan_mapping = config.get("fan_model_mapping", {})
    
    def get_fan_model(self, fan_id: str) -> str:
        return self._fan_mapping.get(fan_id, "default")
    
    def get_model_config(self, model_id: str) -> Dict[str, Any]:
        return self._models_config.get(model_id, self._models_config.get("default", {}))
    
    def get_fan_config(self, fan_id: str) -> Dict[str, Any]:
        model_id = self.get_fan_model(fan_id)
        return self.get_model_config(model_id)
    
    def get_thresholds(self, fan_id: str) -> Dict[str, Any]:
        config = self.get_fan_config(fan_id)
        return config.get("thresholds", {})
    
    def get_health_weights(self, fan_id: str) -> Dict[str, float]:
        config = self.get_fan_config(fan_id)
        return config.get("health_weights", {})
    
    def get_window_size(self, fan_id: str) -> int:
        config = self.get_fan_config(fan_id)
        return config.get("window_size", 2880)
    
    def get_filter_config(self, fan_id: str) -> Dict[str, Any]:
        config = self.get_fan_config(fan_id)
        return {
            "window": config.get("filter_window", 5),
            "sigma_threshold": config.get("sigma_threshold", 3.0)
        }
    
    def get_all_models(self) -> Dict[str, Any]:
        return self._models_config
    
    def reload(self):
        self._load_config()
