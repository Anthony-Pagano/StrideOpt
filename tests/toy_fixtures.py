from datetime import date
from optimiser.model.toy import ToyModel, ToyWorkout

DAY = date(2026, 1, 5)                  # a Monday
MODEL = ToyModel(fitness_decay=1, fatigue_decay=2, fatigue_cap=10, fitness_cap=20,
                 base_time_s=1000, seconds_per_fitness=10, race_fatigue_penalty_s=2,
                 initial_fitness=0, initial_fatigue=0)
HARD = ToyWorkout("hard", 60, gain=3, load=6)
REST = ToyWorkout("rest", 0, gain=0, load=0)
