"""Constant prediction to exercise duplicate detection without reading labels."""
import json
import sys


def predict(request):
    chair = dict(label="chair", center=[0, 0, .45], size=[.5, .5, .9], confidence=.8)
    table = dict(label="table", center=[1, 1, .4], size=[1.2, .8, .8], confidence=.9)
    return dict(v=1, id=request["id"], objects=[chair, chair, table])


if __name__ == "__main__":
    print(json.dumps(predict(json.load(sys.stdin))))
