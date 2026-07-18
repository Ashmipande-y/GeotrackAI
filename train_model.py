import random
import pickle
import numpy as np
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report

random.seed(42)
np.random.seed(42)

X=[]
y=[]

SAMPLES = 15000

for _ in range(SAMPLES):

    # ---------------- BASIC FEATURES ----------------
    dist = random.uniform(0,1000)
    speed = random.uniform(0,60)
    hour = random.randint(0,23)

    # ---------------- BEHAVIOR FEATURES ----------------
    accel = random.uniform(-5,5)           # acceleration
    turn_rate = random.uniform(0,120)      # turning angle per min
    idle_time = random.uniform(0,600)      # seconds stopped
    day = random.randint(0,6)              # weekday

    night = 1 if hour>20 or hour<5 else 0
    weekend = 1 if day>=5 else 0

    # ---------------- PROBABILISTIC RISK ----------------
    risk_score = (
        (dist/1000)*0.35 +
        (speed/60)*0.20 +
        abs(accel)/5*0.15 +
        (turn_rate/120)*0.10 +
        night*0.10 +
        weekend*0.05 +
        (idle_time/600)*0.05 +
        random.uniform(-0.05,0.05)   # noise
    )

    label = 1 if risk_score > 0.55 else 0

    X.append([
        dist, speed, hour,
        accel, turn_rate, idle_time,
        night, weekend
    ])
    y.append(label)

# ---------------- TRAIN TEST SPLIT ----------------
X_train,X_test,y_train,y_test = train_test_split(X,y,test_size=0.2)

# ---------------- MODEL ----------------
model = GradientBoostingClassifier(
    n_estimators=200,
    learning_rate=0.05,
    max_depth=3
)

model.fit(X_train,y_train)

# ---------------- EVALUATION ----------------
pred = model.predict(X_test)

print("\nMODEL PERFORMANCE\n")
print(classification_report(y_test,pred))

# ---------------- FEATURE IMPORTANCE ----------------
features = [
    "distance","speed","hour",
    "acceleration","turn_rate","idle_time",
    "night","weekend"
]

print("\nFeature Importance:\n")
for f,imp in sorted(zip(features,model.feature_importances_),key=lambda x:x[1],reverse=True):
    print(f"{f:15} {imp:.3f}")

# ---------------- SAVE MODEL ----------------
package = {
    "model": model,
    "features": features,
    "version": "2.0-pro"
}

pickle.dump(package, open("model.pkl","wb"))

print("\nMODEL SAVED → model.pkl")