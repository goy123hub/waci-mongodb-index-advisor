"""Compare 100k recommendations offline. No index builds or benchmark runs."""

from .pilot import MIXES, RESULTS, inputs, save
from .score import ABLATIONS, recommend


def key_set(result):
    # Ranking order can change even when all selected indexes stay the same.
    return {tuple(map(tuple, key)) for key in result["index_set"]["indexes"]}


def main():
    folder = RESULTS / "ablations"
    folder.mkdir(parents=True, exist_ok=True)
    summary = []
    for mix in MIXES:
        reports = inputs(mix)
        full = recommend(*reports)
        for variant in (None,) + ABLATIONS:
            result = full if variant is None else recommend(*reports, ablation=variant)
            selected = [q for row in result["ranked"] if row["decision"] == "selected"
                        for q in row["queries"]]
            name = result["index_set"]["name"]
            if variant:
                save(folder / f"100k-{mix}-{variant}-2103.json", result)
                save(folder / f"100k-{mix}-{variant}-indexes.json", result["index_set"])
            summary.append({"mix": mix, "method": name, "queries_in_rank_order": selected,
                            "index_count": len(key_set(result)),
                            "same_indexes_as_full": key_set(result) == key_set(full),
                            "estimated_bytes": result["estimated_selected_bytes"]})
            print(mix, name, selected, result["estimated_selected_bytes"])
    save(folder / "100k-summary-2103.json", {
        "collection": "bookings_100k", "training_seed": 2103, "dataset_seed": 2102,
        "sample_seed": 2104, "comparison": "offline recommendations", "rows": summary,
    })


if __name__ == "__main__":
    main()
