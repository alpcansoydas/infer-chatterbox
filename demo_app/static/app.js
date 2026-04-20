const form = document.getElementById("generation-form");
const submitButton = document.getElementById("submit-button");
const statusMessage = document.getElementById("status-message");
const ttftValue = document.getElementById("ttft-value");
const totalTimeValue = document.getElementById("total-time-value");
const chunkCountValue = document.getElementById("chunk-count-value");
const audioPlayer = document.getElementById("audio-player");

function formatSeconds(value) {
  if (typeof value !== "number" || Number.isNaN(value)) {
    return "-";
  }

  return `${value.toFixed(3)} s`;
}

function resetUi() {
  statusMessage.textContent = "Preparing request...";
  ttftValue.textContent = "-";
  totalTimeValue.textContent = "-";
  chunkCountValue.textContent = "0";
  audioPlayer.removeAttribute("src");
  audioPlayer.load();
}

function setBusy(isBusy) {
  submitButton.disabled = isBusy;
  submitButton.textContent = isBusy ? "Generating..." : "Start Streaming Generation";
}

function readFileAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result);
      const [, base64Payload = ""] = result.split(",", 2);
      resolve(base64Payload);
    };
    reader.onerror = () => reject(new Error("Could not read the selected audio file."));
    reader.readAsDataURL(file);
  });
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const audioFile = document.getElementById("audio-prompt").files[0];
  if (!audioFile) {
    statusMessage.textContent = "Select a reference audio file first.";
    return;
  }

  resetUi();
  setBusy(true);

  let socket;
  let completed = false;

  try {
    const audioPromptBase64 = await readFileAsBase64(audioFile);
    const wsProtocol = window.location.protocol === "https:" ? "wss" : "ws";
    socket = new WebSocket(`${wsProtocol}://${window.location.host}/ws/generate`);

    socket.addEventListener("open", () => {
      statusMessage.textContent = "Request sent. Waiting for the model...";
      socket.send(
        JSON.stringify({
          text: document.getElementById("text").value.trim(),
          audio_prompt_name: audioFile.name,
          audio_prompt_base64: audioPromptBase64,
          chunk_size: Number(document.getElementById("chunk-size").value),
          exaggeration: Number(document.getElementById("exaggeration").value),
          cfg_weight: Number(document.getElementById("cfg-weight").value),
          temperature: Number(document.getElementById("temperature").value),
        }),
      );
    });

    socket.addEventListener("message", (messageEvent) => {
      const eventData = JSON.parse(messageEvent.data);

      if (typeof eventData.chunks_generated === "number") {
        chunkCountValue.textContent = String(eventData.chunks_generated);
      }

      switch (eventData.type) {
        case "status":
          statusMessage.textContent = eventData.message;
          break;
        case "metrics":
          ttftValue.textContent = formatSeconds(eventData.ttft_seconds);
          statusMessage.textContent = "First streamed chunk received.";
          break;
        case "progress":
          statusMessage.textContent = `Streaming chunk ${eventData.chunks_generated}...`;
          break;
        case "complete":
          completed = true;
          ttftValue.textContent = formatSeconds(eventData.ttft_seconds);
          totalTimeValue.textContent = formatSeconds(eventData.full_generation_seconds);
          audioPlayer.src = `data:audio/wav;base64,${eventData.audio_base64}`;
          audioPlayer.load();
          statusMessage.textContent = "Streaming generation finished.";
          socket.close();
          break;
        case "error":
          completed = true;
          statusMessage.textContent = `Error: ${String(eventData.message)}`;
          socket.close();
          break;
        default:
          statusMessage.textContent = "Received an unknown event from the server.";
      }
    });

    socket.addEventListener("close", () => {
      setBusy(false);
      if (!completed && !statusMessage.textContent.startsWith("Error:")) {
        statusMessage.textContent = "Connection closed before completion.";
      }
    });

    socket.addEventListener("error", () => {
      statusMessage.textContent = "WebSocket connection failed.";
      setBusy(false);
    });
  } catch (error) {
    statusMessage.textContent = `Error: ${error.message}`;
    setBusy(false);
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.close();
    }
  }
});
