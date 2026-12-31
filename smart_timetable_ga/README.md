# Smart College Timetable Generator Using Genetic Algorithm

A full-stack, role-based College Timetable Management System powered by a **Genetic Algorithm (GA)** implemented from scratch in Python, with a Flask + SQLite backend, Chart.js analytics, Light/Dark mode UI, and PDF/Excel exports.

---

## 1. Project Architecture

```mermaid
flowchart LR
    UI["Responsive Web UI (HTML/CSS/JS + Chart.js)"] -->|REST + CSRF| Flask["Flask Backend (RBAC & Session Auth)"]
    Flask --> GA["Genetic Algorithm Engine (genetic_algorithm.py)"]
    Flask --> Exp["PDF & Excel Exporter (exports.py)"]
    Flask --> DB[("SQLite Database (timetable.db)")]
```

---

## 2. Database ER Diagram

```mermaid
erDiagram
    ROLES ||--o{ USERS : has
    USERS ||--o| FACULTY : "maps to"
    USERS ||--o| STUDENTS : "maps to"
    DEPARTMENTS ||--o{ FACULTY : employs
    DEPARTMENTS ||--o{ SUBJECTS : offers
    DEPARTMENTS ||--o{ STUDENT_BATCHES : contains
    STUDENT_BATCHES ||--o{ STUDENTS : enrolls
    FACULTY ||--o{ SUBJECTS : teaches
    TIMETABLES ||--o{ TIMETABLE_ENTRIES : contains
    SUBJECTS ||--o{ TIMETABLE_ENTRIES : scheduled_in
    CLASSROOMS ||--o{ TIMETABLE_ENTRIES : hosts
    STUDENT_BATCHES ||--o{ TIMETABLE_ENTRIES : attends
```

---

## 3. Genetic Algorithm Explanation & Pseudocode

### Chromosome Representation
Each chromosome is a list of `Gene` objects representing all required weekly lectures:
`Gene(day, period, faculty_id, subject_id, classroom_id, batch_id)`

### Hard & Soft Constraints
- **Hard Constraints** (Penalty = 100 each):
  - No teacher double-booking at `(day, period)`.
  - No classroom double-booking at `(day, period)`.
  - No student batch double-booking at `(day, period)`.
  - Classroom capacity ≥ batch student count.
  - Lab subjects must be scheduled in laboratory rooms.
  - Respects faculty unavailability slots.
- **Soft Constraints** (Penalty = 3–5 each):
  - Avoid consecutive lectures of the same subject.
  - Minimize idle gaps in a batch's daily schedule.
  - Balance daily lecture load across the week.

### Pseudocode
```text
1. Initialize population P of N random valid chromosomes
2. For generation = 1 to MAX_GENERATIONS:
   a. Evaluate fitness(c) for each chromosome c in P
   b. Track best_chromosome and fitness_history
   c. If hard_violations == 0 and soft_penalties == 0: break
   d. Carry top E elite chromosomes to next_population
   e. While len(next_population) < N:
      - Select parent1, parent2 via Tournament Selection
      - Perform Single-Point Crossover -> child1, child2
      - Apply Mutation (random day/period/room)
      - Add children to next_population
   f. P = next_population
3. Return best_chromosome and GA metrics
```

---

## 4. Installation & Execution

```bash
cd smart_timetable_ga
../venv/bin/python3 run.py
```

Open `http://127.0.0.1:5050` in your browser.

### Demo Credentials
| Role | Username | Password |
| :--- | :--- | :--- |
| **Admin** | `admin` | `admin123` |
| **Faculty** | `prof.verma` | `faculty123` |
| **Student** | `student1` | `student123` |

---

## 5. Running Tests

```bash
cd smart_timetable_ga
../venv/bin/python3 -m unittest discover -s tests -v
```
