"""Genetic Algorithm Engine for Smart College Timetable Generation."""

from dataclasses import dataclass, field
import random
from typing import Dict, List, Optional, Set, Tuple


@dataclass
class LectureRequirement:
    """A single required lecture session to be scheduled."""
    subject_id: int
    subject_code: str
    subject_name: str
    faculty_id: int
    batch_id: int
    batch_size: int
    is_lab: bool


@dataclass
class ClassroomInfo:
    """Available classroom or laboratory."""
    id: int
    room_number: str
    capacity: int
    is_lab: bool


@dataclass
class Gene:
    """A single lecture assignment in a chromosome."""
    day: str
    period: int
    faculty_id: int
    subject_id: int
    classroom_id: int
    batch_id: int
    is_lab: bool
    batch_size: int


@dataclass
class GAResult:
    """Output of the Genetic Algorithm run."""
    best_chromosome: List[Gene]
    initial_fitness: float
    final_fitness: float
    generations_run: int
    hard_violations: int
    soft_penalties: float
    fitness_history: List[float] = field(default_factory=list)
    conflict_details: List[str] = field(default_factory=list)


class TimetableGeneticAlgorithm:
    """Genetic Algorithm optimizer for college timetable scheduling."""

    HARD_PENALTY = 100.0
    SOFT_CONSECUTIVE_PENALTY = 5.0
    SOFT_GAP_PENALTY = 4.0
    SOFT_IMBALANCE_PENALTY = 3.0

    def __init__(
        self,
        requirements: List[LectureRequirement],
        classrooms: List[ClassroomInfo],
        working_days: List[str],
        periods_per_day: int,
        lunch_period: int = 4,
        unavailable_slots: Optional[Set[Tuple[int, str, int]]] = None,
        population_size: int = 60,
        generations: int = 120,
        mutation_rate: float = 0.12,
        crossover_rate: float = 0.85,
        elitism_count: int = 4,
        tournament_size: int = 3,
        seed: Optional[int] = None,
    ) -> None:
        self.requirements = requirements
        self.classrooms = classrooms
        self.working_days = working_days
        self.periods_per_day = periods_per_day
        self.lunch_period = lunch_period
        self.unavailable_slots = unavailable_slots or set()
        self.population_size = max(10, population_size)
        self.generations = max(1, generations)
        self.mutation_rate = mutation_rate
        self.crossover_rate = crossover_rate
        self.elitism_count = min(elitism_count, self.population_size // 2)
        self.tournament_size = min(tournament_size, self.population_size)

        if seed is not None:
            random.seed(seed)

        self.valid_periods = [
            p for p in range(1, periods_per_day + 1) if p != lunch_period
        ]
        self.room_map: Dict[int, ClassroomInfo] = {r.id: r for r in classrooms}
        self.lab_rooms = [r for r in classrooms if r.is_lab]
        self.theory_rooms = [r for r in classrooms if not r.is_lab]

    def _random_room_for(self, req: LectureRequirement) -> ClassroomInfo:
        if req.is_lab and self.lab_rooms:
            return random.choice(self.lab_rooms)
        if not req.is_lab and self.theory_rooms:
            return random.choice(self.theory_rooms)
        return random.choice(self.classrooms)

    def _create_chromosome(self) -> List[Gene]:
        chromosome: List[Gene] = []
        for req in self.requirements:
            day = random.choice(self.working_days)
            period = random.choice(self.valid_periods)
            room = self._random_room_for(req)
            chromosome.append(
                Gene(
                    day=day,
                    period=period,
                    faculty_id=req.faculty_id,
                    subject_id=req.subject_id,
                    classroom_id=room.id,
                    batch_id=req.batch_id,
                    is_lab=req.is_lab,
                    batch_size=req.batch_size,
                )
            )
        return chromosome

    def evaluate_fitness(
        self, chromosome: List[Gene]
    ) -> Tuple[float, int, float, List[str]]:
        """
        Evaluate chromosome fitness.
        Returns: (fitness_score_0_to_100, hard_violations, soft_penalties, conflict_details)
        """
        hard_violations = 0
        soft_penalties = 0.0
        conflicts: List[str] = []

        teacher_slots: Dict[Tuple[int, str, int], int] = {}
        room_slots: Dict[Tuple[int, str, int], int] = {}
        batch_slots: Dict[Tuple[int, str, int], int] = {}
        batch_day_periods: Dict[Tuple[int, str], List[Tuple[int, int]]] = {}

        for gene in chromosome:
            t_key = (gene.faculty_id, gene.day, gene.period)
            r_key = (gene.classroom_id, gene.day, gene.period)
            b_key = (gene.batch_id, gene.day, gene.period)

            # Hard 1: Teacher double-booked
            teacher_slots[t_key] = teacher_slots.get(t_key, 0) + 1
            if teacher_slots[t_key] > 1:
                hard_violations += 1
                conflicts.append(
                    f"Teacher #{gene.faculty_id} double-booked on {gene.day} P{gene.period}"
                )

            # Hard 2: Classroom double-booked
            room_slots[r_key] = room_slots.get(r_key, 0) + 1
            if room_slots[r_key] > 1:
                hard_violations += 1
                conflicts.append(
                    f"Room #{gene.classroom_id} double-booked on {gene.day} P{gene.period}"
                )

            # Hard 3: Batch double-booked
            batch_slots[b_key] = batch_slots.get(b_key, 0) + 1
            if batch_slots[b_key] > 1:
                hard_violations += 1
                conflicts.append(
                    f"Batch #{gene.batch_id} has overlapping lectures on {gene.day} P{gene.period}"
                )

            # Hard 4: Room capacity
            room = self.room_map.get(gene.classroom_id)
            if room and room.capacity < gene.batch_size:
                hard_violations += 1
                conflicts.append(
                    f"Room {room.room_number} capacity ({room.capacity}) < batch size ({gene.batch_size})"
                )

            # Hard 5: Lab session must use a laboratory
            if gene.is_lab and room and not room.is_lab:
                hard_violations += 1
                conflicts.append(
                    f"Lab subject #{gene.subject_id} assigned to non-lab room {room.room_number}"
                )

            # Hard 6: Faculty unavailability
            if t_key in self.unavailable_slots:
                hard_violations += 1
                conflicts.append(
                    f"Faculty #{gene.faculty_id} unavailable on {gene.day} P{gene.period}"
                )

            bd_key = (gene.batch_id, gene.day)
            batch_day_periods.setdefault(bd_key, []).append((gene.period, gene.subject_id))

        # Soft constraints: consecutive same subject, gaps, and daily distribution
        for (batch_id, day), entries in batch_day_periods.items():
            entries.sort(key=lambda x: x[0])
            periods = [p for p, _ in entries]
            subjects = [s for _, s in entries]

            # Soft 1: Consecutive lectures of same subject
            for i in range(len(entries) - 1):
                if subjects[i] == subjects[i + 1] and periods[i + 1] - periods[i] == 1:
                    soft_penalties += self.SOFT_CONSECUTIVE_PENALTY

            # Soft 2: Excessive gaps in batch schedule
            if len(periods) > 1:
                span = periods[-1] - periods[0] + 1
                lunch_in_span = 1 if (periods[0] < self.lunch_period < periods[-1]) else 0
                gaps = span - len(periods) - lunch_in_span
                if gaps > 0:
                    soft_penalties += gaps * self.SOFT_GAP_PENALTY

            # Soft 3: Unbalanced daily load (too many lectures on one day)
            ideal_per_day = max(1, len(self.requirements) // max(1, len(self.working_days)))
            if len(entries) > ideal_per_day + 1:
                soft_penalties += (len(entries) - (ideal_per_day + 1)) * self.SOFT_IMBALANCE_PENALTY

        total_penalty = hard_violations * self.HARD_PENALTY + soft_penalties
        fitness = round(100.0 / (1.0 + total_penalty / 100.0), 2)
        return fitness, hard_violations, soft_penalties, conflicts[:25]

    def _tournament_select(
        self, population: List[List[Gene]], fitnesses: List[float]
    ) -> List[Gene]:
        indices = random.sample(range(len(population)), self.tournament_size)
        best_idx = max(indices, key=lambda idx: fitnesses[idx])
        return [Gene(**vars(g)) for g in population[best_idx]]

    def _crossover(
        self, parent1: List[Gene], parent2: List[Gene]
    ) -> Tuple[List[Gene], List[Gene]]:
        if len(parent1) < 2 or random.random() > self.crossover_rate:
            return (
                [Gene(**vars(g)) for g in parent1],
                [Gene(**vars(g)) for g in parent2],
            )
        point = random.randint(1, len(parent1) - 1)
        child1 = [Gene(**vars(g)) for g in parent1[:point]] + [
            Gene(**vars(g)) for g in parent2[point:]
        ]
        child2 = [Gene(**vars(g)) for g in parent2[:point]] + [
            Gene(**vars(g)) for g in parent1[point:]
        ]
        return child1, child2

    def _mutate(self, chromosome: List[Gene]) -> List[Gene]:
        for i, gene in enumerate(chromosome):
            if random.random() < self.mutation_rate:
                req = self.requirements[i]
                gene.day = random.choice(self.working_days)
                gene.period = random.choice(self.valid_periods)
                if random.random() < 0.5:
                    gene.classroom_id = self._random_room_for(req).id
        return chromosome

    def run(self) -> GAResult:
        """Execute the Genetic Algorithm and return the best timetable found."""
        if not self.requirements or not self.classrooms or not self.working_days or not self.valid_periods:
            return GAResult(
                best_chromosome=[],
                initial_fitness=0.0,
                final_fitness=0.0,
                generations_run=0,
                hard_violations=0,
                soft_penalties=0.0,
                fitness_history=[],
                conflict_details=["Insufficient inputs (subjects, classrooms, or timings)."],
            )

        population = [self._create_chromosome() for _ in range(self.population_size)]
        fitness_history: List[float] = []

        best_chromosome: List[Gene] = []
        best_fitness = -1.0
        best_hard = 999999
        best_soft = 999999.0
        best_conflicts: List[str] = []
        initial_fitness = 0.0
        generations_run = 0

        for gen in range(1, self.generations + 1):
            generations_run = gen
            evaluated = [self.evaluate_fitness(chrom) for chrom in population]
            fitnesses = [ev[0] for ev in evaluated]

            gen_best_idx = max(range(len(population)), key=lambda i: fitnesses[i])
            gen_best_fit, gen_hard, gen_soft, gen_conflicts = evaluated[gen_best_idx]

            if gen == 1:
                initial_fitness = gen_best_fit

            if gen_best_fit > best_fitness:
                best_fitness = gen_best_fit
                best_hard = gen_hard
                best_soft = gen_soft
                best_conflicts = gen_conflicts
                best_chromosome = [Gene(**vars(g)) for g in population[gen_best_idx]]

            fitness_history.append(best_fitness)

            # Termination condition: optimal conflict-free schedule found
            if best_hard == 0 and best_soft == 0.0:
                break

            # Elitism
            sorted_indices = sorted(
                range(len(population)), key=lambda i: fitnesses[i], reverse=True
            )
            next_population: List[List[Gene]] = [
                [Gene(**vars(g)) for g in population[idx]]
                for idx in sorted_indices[: self.elitism_count]
            ]

            # Selection, Crossover, Mutation
            while len(next_population) < self.population_size:
                p1 = self._tournament_select(population, fitnesses)
                p2 = self._tournament_select(population, fitnesses)
                c1, c2 = self._crossover(p1, p2)
                next_population.append(self._mutate(c1))
                if len(next_population) < self.population_size:
                    next_population.append(self._mutate(c2))

            population = next_population

        return GAResult(
            best_chromosome=best_chromosome,
            initial_fitness=initial_fitness,
            final_fitness=best_fitness,
            generations_run=generations_run,
            hard_violations=best_hard,
            soft_penalties=best_soft,
            fitness_history=fitness_history,
            conflict_details=best_conflicts,
        )
