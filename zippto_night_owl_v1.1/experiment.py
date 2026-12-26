"""Free delivery vs control (M4). Run after analysis.py, in the same folder."""
import glob
import numpy as np
import pandas as pd
from scipy import stats

orders = pd.read_parquet("dashboard.parquet")
users = pd.read_csv(glob.glob("exp*assignment.csv")[0])
customers = pd.read_csv(glob.glob("customer*.csv")[0])
users = users.merge(customers, on="customer_id", how="left")

post = orders[orders.since_launch]
night = post[post.period == "night"]
pre = orders[~orders.since_launch]
u = users.set_index("customer_id")
u["pre_orders"] = pre.groupby("customer_id").size()
u["night_orders"] = night.groupby("customer_id").size()
u["margin_all"] = post.groupby("customer_id").before_store.sum()
u["margin_night"] = night.groupby("customer_id").before_store.sum()
u = u.fillna({"pre_orders": 0, "night_orders": 0, "margin_all": 0, "margin_night": 0})
u["converted"] = (u.night_orders > 0).astype(float)
u["night_aov"] = night.groupby("customer_id").gmv.mean()  # stays blank for non-buyers

def compare(column):
    t = u.loc[u.experiment_group == "free_delivery", column].dropna()
    c = u.loc[u.experiment_group == "control", column].dropna()
    diff = t.mean() - c.mean()
    se = np.sqrt(t.var() / len(t) + c.var() / len(c))
    return {"metric": column, "free_delivery": t.mean(), "control": c.mean(), "difference": diff,
            "ci_low": diff - 1.96 * se, "ci_high": diff + 1.96 * se,
            "p_value": stats.ttest_ind(t, c, equal_var=False).pvalue}

print("== Randomisation check")
counts = u.experiment_group.value_counts()
print(counts.to_dict(), "50/50 split p =", stats.chisquare(counts).pvalue)
table = pd.crosstab(u.city, u.experiment_group)
print(table, "\ncity balance p =", stats.chi2_contingency(table)[1])
print(pd.DataFrame([compare("pre_orders")]).round(4).to_string(index=False))

print("\n== Effects per assigned user (AOV is per user who ordered at night)")
results = pd.DataFrame([compare(m) for m in
                        ["converted", "night_orders", "night_aov", "margin_night", "margin_all"]])
print(results.round(4).to_string(index=False))
results.to_csv("experiment_results.csv", index=False)

print("\n== Novelty check: night orders per assigned user by week")
weekly = night[night.experiment_group != "not assigned"]
weekly = weekly.groupby(["week", "experiment_group"]).size().unstack(fill_value=0) / counts
weekly["lift_pct"] = 100 * (weekly.free_delivery / weekly.control - 1)
print(weekly.round(4))
weekly.to_csv("experiment_weekly.csv")
