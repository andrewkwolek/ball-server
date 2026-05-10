# Nimble Bouncing Ball Tracker

A minimal client-server web application utilizing WebTransport, WebRTC, and basic Computer Vision.

### Running with Docker
1. **Build**
  ```docker build -t nimble-server .```
2. **Run**
  ```docker run -p 4000:4000/tcp -p 4433:4433/udp nimble-server```
3. **Open**
  Go to ```http://localhost:4000``` in browser (I used Chrome)

### Running with Python
1. **Install requirements**
  ```pip install -r requirements.txt```
2. **Run**
  ```python -m server.server```

### Run tests
  ```pytest tests/test_server.py```

## High-Level Design
Honestly, a lot of this was figuring out how to mash different asynchronous Python libraries together. Here is how it basically works:

- The Server (server.py & simulation.py): It runs a Python asyncio loop that runs three things at once: a basic web server to load the HTML, a WebTransport server for sending data, and a WebRTC server for streaming video. To make the "synthetic video", I used pymunk for the ball physics and pygame to draw it, sending those frames to the browser at 50 FPS.

- The Client (index.html): The browser gets the video stream and draws it onto a hidden HTML <canvas>. I wrote a basic JavaScript loop that scans the pixels looking for a cluster of red to guess where the center of the ball is. At the same time, it's listening to the WebTransport connection to get the actual math coordinates from the server, and calculates how far off my pixel-guessing code was.

## Frontend-Backend Message Flow
1. Load Page: You go to localhost:4000. The server generates a temporary security certificate on the fly and sneaks the hash into the index.html file so Chrome doesn't block the connection.

2. WebTransport Connects: The browser opens a WebTransport session to port 4433.

3. WebRTC Handshake: Usually WebRTC uses normal HTTP for its setup (SDP offers and answers), but I routed this through a WebTransport Bidirectional Stream to keep everything in one place.

4. Streaming: Once connected, aiortc streams the video of the bouncing ball. At the exact same time, the server packs the real (timestamp, x, y) coordinates into small binary packets and sends them over WebTransport Datagrams so the browser can check its math.*Datagrams*.

## Major Design Decisions & Tradeoffs

1. Generating Certificates on the Fly
WebTransport requires secure connections (even on localhost). Instead of messing with .pem files, bash scripts, and Docker volume mounts, I set up the Python server to just generate a fake certificate in-memory right when it boots up.

Tradeoff: It's a bit hacky, but it makes the app completely "plug-and-play." I did leave a fallback in the code to read CERT_PATH environment variables if they exist. This was the part I understood the least, but got something to work.

2. Basic Color Checking instead of OpenCV
To find the ball in the browser, I just wrote a loop that checks if a pixel's Red value is way higher than its Green and Blue values.

Tradeoff: When WebRTC compresses the video to send it, the colors blur and bleed together at the edges of the ball. Because of this, my "is it red?" check had to be pretty loose. It tracks the ball successfully, but it's not perfectly accurate.
