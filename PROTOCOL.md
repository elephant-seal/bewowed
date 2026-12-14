# Inventory protocol v1

An adapter receives one inventory request and returns one inventory response. The complete JSON Schema is in [`protocol.json`](protocol.json). It accepts exactly one request or response document. All fields are required as shown by the schema. Unknown fields are rejected.

## Subprocess exchange

The runner starts a fresh adapter subprocess for each case. It writes one UTF-8 JSON request followed by a newline to the subprocess's standard input. The adapter writes exactly one UTF-8 JSON response followed by a newline to standard output, then exits. Standard output is reserved for that response. Diagnostics belong on standard error. The runner checks the response schema and verifies that its `id` matches the request. It does not repair malformed output.

A request contains all image data inline. Each `views[].png` value is the base64 encoding of the PNG file bytes. `views[].camera` is fixture-defined orthographic camera metadata. Its fields, coordinate frame, image dimensions, and projection conventions are defined by the fixture. Adapters must interpret that metadata as provided and return axis-aligned centers and positive sizes in the request's world coordinate frame, in metres. The schema intentionally leaves camera metadata open so fixtures can document the fields they use.

The allowed inventory labels are `chair`, `table`, `sofa`, `bed`, and `cabinet`. Responses may contain zero to 100 objects. Each object has a world-space `center` and positive axis-aligned `size`, both three-number arrays, plus a confidence from 0 through 1. Repeated predictions are retained. The scorer handles duplicates.

## Adapter trust and isolation

A fresh subprocess per case limits accidental in-process state sharing, but it is not a security sandbox. Adapter code can generally read files and environment variables and may use the network or start child processes, depending on the host. Use this protocol only with trusted adapters unless the runner independently applies an operating-system sandbox, resource limits, a read-only case mount, and network restrictions. Do not expose credentials or scorer-only files to an adapter. Fresh processes also do not prevent state held by external services or hosted model providers.

## Demo cameras

The demo renders plain cuboids from the front, back and above. The overhead
view resolves depth along the other cameras' sight lines. The floor grid has
one-metre spacing. World +Z points up. Reshape camera_to_world into four rows
of four numbers. Its columns give right, down, forward and camera position.
Subtract the position from a world point, take dot products with right and
down, multiply by pixels_per_metre, then add (cx, cy) to get pixel coordinates.

## ARKitScenes cameras

Each view contains an RGB PNG and camera metadata with a timestamp in seconds,
intrinsics [width, height, fx, fy, cx, cy] in pixels and world_to_camera
[rx, ry, rz, tx, ty, tz]. The first three values are an axis-angle vector
in radians. Apply its Rodrigues rotation to a world point and then add the
translation in metres. The camera axes point right, down and forward.
For positive camera Z, pixels are (fx X/Z + cx, fy Y/Z + cy).
Responses use world coordinates with +Z up. Gold sizes are the full extents
of the enclosing world-axis-aligned boxes.
