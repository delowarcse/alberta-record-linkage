"""Regenerate the small synthetic sample committed in data/sample/.

1,600 records (1,000 health, 400 social services, 200 housing) from 400 fake
people, seed 42. Used by the hosted app, the tutorial and configs/sample.yaml.
"""

from pathlib import Path

from linkage import synth

if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "data" / "sample"
    for name, path in synth.write(out, seed=42, population=400, scale=0.02).items():
        print(f"wrote {name}: {path}")
