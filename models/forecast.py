"""Demand forecast: tickets per show, learned only from real sales of shows that have ended."""
import pandas as pd

from database import now
from services import analytics

MIN_SHOWS = 60
MIN_DAYS = 14


def _features(shows):
    day = pd.to_datetime(shows["show_date"]).dt.day_of_week
    base = pd.DataFrame({
        "weekday": day, "weekend": (day >= 4).astype(int),
        "hour": shows["show_time"].str[:2].astype(int),
        "capacity": shows["capacity"], "price": shows["price"].fillna(0) / 100})
    names = pd.get_dummies(shows[["movie", "theatre", "format"]], dtype=int)
    return pd.concat([base, names], axis=1)


def forecast(theatre_ids):
    """{'ready': False, 'message': ...} or a forecast with its measured error."""
    shows = analytics.occupancy(theatre_ids, samples=False).sort_values("starts_at").reset_index(drop=True)
    past = shows[shows["starts_at"] < now()]
    days = past["show_date"].nunique()
    if len(past) < MIN_SHOWS or days < MIN_DAYS or past["sold"].sum() == 0:
        return {"ready": False, "message":
                f"Not enough history to forecast yet: {len(past)} completed shows over {days} day{"s" if days != 1 else ""} with "
                f"{int(past['sold'].sum())} tickets sold. At least {MIN_SHOWS} shows over {MIN_DAYS} days "
                "with sales are needed. Sample sales are never used for a forecast."}
    # Loaded here because scikit-learn is slow to import and rarely needed.
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.metrics import mean_absolute_error

    features = _features(shows)
    split = int(len(past) * 0.8)                 # train on the past, test on what followed
    model = RandomForestRegressor(n_estimators=200, min_samples_leaf=3, random_state=0)
    model.fit(features.iloc[:split], past["sold"].iloc[:split])
    actual = past["sold"].iloc[split:]
    error = mean_absolute_error(actual, model.predict(features.iloc[split:len(past)]))
    baseline = mean_absolute_error(actual, [past["sold"].iloc[:split].mean()] * len(actual))

    model.fit(features.iloc[:len(past)], past["sold"])
    future = shows.iloc[len(past):].copy()
    if len(future):
        predicted = model.predict(features.iloc[len(past):])
        future["predicted"] = [round(min(c, max(s, p)), 1) for p, s, c in
                               zip(predicted, future["sold"], future["capacity"])]
    else:
        future["predicted"] = []
    return {"ready": True, "error": error, "baseline": baseline, "trained_on": len(past), "shows": future}
