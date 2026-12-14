import mysql.connector

db = mysql.connector.connect(
    host="127.0.0.1",
    user="root",
    password="Manasvi@1820",
    database="smart_canteen",
    auth_plugin="mysql_native_password"
)

cursor = db.cursor(buffered=True)