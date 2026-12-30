"""手順書メーカーを起動する。--remove を付けると、この PC から消す。"""

import sys

if "--remove" in sys.argv:
    from tejun.setup import remove as main
else:
    from tejun.app import main

sys.exit(main())
