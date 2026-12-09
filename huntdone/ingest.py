"""Operator-only ingestion. Configure approved boards after reviewing commercial permission."""
import os,time
from .store import Store
from .catalog import approved_boards,fetch_board

def main():
    store=Store(os.getenv('HD_DATA','var')); boards=approved_boards()
    if not boards: print('No approved boards configured. No network calls made.');return
    for board in boards:
        try:
            jobs=fetch_board(board)
            with store.tx() as c:
                for j in jobs:store.upsert(c,j)
            print(f"{board['company']}: {len(jobs)} fetched")
        except Exception as e:print(f"{board.get('company','Board')}: {type(e).__name__}; existing catalog retained")
        time.sleep(.5)
if __name__=='__main__':main()
