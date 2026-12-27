"""Optional local consumers of the V1 observation stream."""
from typing import Protocol
import numpy as np


class Observer(Protocol):
    def on_sample(self, battle_id: int, frame: np.ndarray, observation: dict) -> None:
        """Read-only frame and HUD observations, valid until this call returns."""
        ...

    def on_event(self, event: dict) -> None:
        """Read-only finalized event with paths relative to the output folder."""
        ...
