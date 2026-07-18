import sqlite3,random,time,math

SITE_LAT=12.9716
SITE_LON=77.5946
RADIUS=500

conn=sqlite3.connect("database.db")
cur=conn.cursor()

cur.execute("""CREATE TABLE IF NOT EXISTS logs(
id TEXT, lat REAL, lon REAL, status TEXT, time REAL)""")

vehicles=[["V1",SITE_LAT,SITE_LON],
          ["V2",SITE_LAT,SITE_LON],
          ["V3",SITE_LAT,SITE_LON]]

def dist(a,b,c,d):
    return math.sqrt((a-c)**2+(b-d)**2)*111000

while True:

    for v in vehicles:

        v[1]+=random.uniform(-0.001,0.001)
        v[2]+=random.uniform(-0.001,0.001)

        status="SAFE"
        if dist(SITE_LAT,SITE_LON,v[1],v[2])>RADIUS:
            status="ALERT"

        cur.execute("INSERT INTO logs VALUES (?,?,?,?,?)",
                    (v[0],v[1],v[2],status,time.time()))
        conn.commit()

        print(v[0],v[1],v[2],status)   # ← ADD THIS

    time.sleep(2)