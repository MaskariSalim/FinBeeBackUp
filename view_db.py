import sqlite3

def view_database():
    # Connect to the local SQLite database
    conn = sqlite3.connect("finbee.db")
    c = conn.cursor()
    
    # Fetch all table names
    c.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = [row[0] for row in c.fetchall()]
    
    print("=" * 60)
    print("         FINBEE SQLITE DATABASE CONTENTS")
    print("=" * 60)
    
    for table in tables:
        print(f"\n[Table: {table}]")
        
        # Get column names
        c.execute(f"PRAGMA table_info({table});")
        columns = [col[1] for col in c.fetchall()]
        print("Columns: " + " | ".join(columns))
        print("-" * 60)
        
        # Get first 10 rows
        c.execute(f"SELECT * FROM {table} LIMIT 15;")
        rows = c.fetchall()
        if not rows:
            print("  (Empty Table / No records)")
        else:
            for row in rows:
                # Format print row nicely
                row_str = " | ".join(str(val) for val in row)
                print(f"  {row_str}")
        print("-" * 60)

if __name__ == "__main__":
    view_database()
