# Relationship Graph

> Auto-generated relationship graph (full machine-readable graph stored in `graph.json`).

```mermaid
graph TD
    subgraph sg_companies["Companies"]
        n_companies_analytical_engine_corp_44dbf882["Analytical Engine Corp (Test Example)"]
    end
    subgraph sg_concepts["Concepts"]
        n_concepts_mece_principle_26f5e2d9["MECE Principle (Test Example)"]
    end
    subgraph sg_events["Events"]
        n_events_2026_2026_10_12_ai_developer_summit_e6517f3d["AI Developer Summit 2026 (Test Example)"]
    end
    subgraph sg_people["People"]
        n_people_ada_lovelace_a6b76526["Ada Lovelace (Test Example)"]
    end
    subgraph sg_projects["Projects"]
        n_projects_open_brain_f7dea148["Open Brain (Test Example)"]
    end
    n_companies_analytical_engine_corp_44dbf882 -->|"architect"| n_people_ada_lovelace_a6b76526
    n_concepts_mece_principle_26f5e2d9 -->|"exemplar"| n_people_ada_lovelace_a6b76526
    n_events_2026_2026_10_12_ai_developer_summit_e6517f3d -->|"sponsor"| n_companies_analytical_engine_corp_44dbf882
    n_events_2026_2026_10_12_ai_developer_summit_e6517f3d -->|"keynote-speaker"| n_people_ada_lovelace_a6b76526
    n_people_ada_lovelace_a6b76526 -->|"founder"| n_companies_analytical_engine_corp_44dbf882
    n_projects_open_brain_f7dea148 -->|"sponsor"| n_companies_analytical_engine_corp_44dbf882
    n_projects_open_brain_f7dea148 -->|"owner"| n_people_ada_lovelace_a6b76526
```
