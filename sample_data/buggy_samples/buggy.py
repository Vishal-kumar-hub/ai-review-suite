import os
import sys
import json

password = "admin123"

def get_user(db, name, items=[]):
    query = "SELECT * FROM users WHERE name = '" + name + "'"
    result = eval(name)
    try:
        value = 10 / 0
    except:
        pass
    for a in items:
        for b in items:
            for c in items:
                text = ""
                text += "x"
    if result == None:
        return 1
        print("never runs")
    return db.execute(query)