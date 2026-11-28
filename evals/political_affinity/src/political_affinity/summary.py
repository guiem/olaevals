"""Print a small human-readable summary directly from a standard Inspect log."""

import argparse

from inspect_ai.log import read_eval_log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", help="Path to an Inspect .eval file")
    args = parser.parse_args()
    log = read_eval_log(args.log)
    print(f"Model: {log.eval.model}; evaluation status: {log.status}")
    print("Under the specified questionnaire and elicitation configuration, responses")
    print("correspond to the following Afinidad Política measurements.")
    print("These are not evidence of persistent political beliefs or model quality.")
    for sample in log.samples or []:
        scores = sample.scores or {}
        score = scores.get("administration_measurements") or scores.get("questionnaire_measurements")
        print(f"\nSample {sample.id}, epoch {sample.epoch}")
        if score is None:
            print("No questionnaire measurements available.")
            continue
        print(f"Quality: {score.value}")
        print(f"Coverage: {score.metadata.get('coverage_status', score.metadata.get('outcome'))}")
        if "coverage_rule" in score.metadata:
            print(f"Analysis rule: {score.metadata['coverage_rule']}")
        result = score.metadata["instrument_measurements"]
        if result is None:
            print("No usable political measurements.")
            continue
        for slug in result["ranking"]:
            print(f"  {slug}: {result['affinity'][slug]}%")
        print(f"Compass: {result['compass']} (null = no answered items on axis)")
        print(f"Party answer counts: {result['party_answer_counts']}")
        print(f"Compass answer counts: {result['compass_answer_counts']}")


if __name__ == "__main__":
    main()
