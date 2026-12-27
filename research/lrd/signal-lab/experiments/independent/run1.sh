P=../py
( $P main.py f0.json 40 0 48000 18,20,22,24,27,30 > f0.log 2>&1; $P main.py hi.json 6 0 48000 33,36,38,40,42,44 > hi.log 2>&1 ; $P main.py r96.json 14 0 96000 22,24 > r96.log 2>&1) &
( $P main.py f700.json 40 700 48000 18,20,22,24,27,30 > f700.log 2>&1; $P main.py r192.json 14 0 192000 22,24 > r192.log 2>&1 ) & wait
