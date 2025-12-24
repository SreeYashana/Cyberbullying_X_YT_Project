import pandas as pd

df = pd.read_csv("dataset.csv")

print("Total samples:", len(df))
print("Label distribution:")
print(df["label"].value_counts())
