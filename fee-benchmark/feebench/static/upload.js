/* Library upload: one request per file so one refusal does not stop the batch.
   Drag-and-drop and the file picker both use this. No browser storage. */
(function () {
  var form = document.getElementById("upload-form");
  if (!form || !window.fetch) return;
  var input = document.getElementById("file-input");
  var drop = document.getElementById("dropzone");
  var results = document.getElementById("upload-results");
  var summary = document.getElementById("upload-summary");
  var tbody = results.querySelector("tbody");
  var tokenInput = form.querySelector('input[name="csrf_token"]');
  var url = form.getAttribute("data-api");

  function addRow(fileName, data) {
    var tr = document.createElement("tr");
    var nameCell = document.createElement("td");
    nameCell.textContent = fileName;
    var resultCell = document.createElement("td");
    if (data.duplicate_of_url) {
      resultCell.appendChild(document.createTextNode("Duplicate of "));
      var link = document.createElement("a");
      link.href = data.duplicate_of_url;
      link.textContent = data.duplicate_of_name || "";
      resultCell.appendChild(link);
      resultCell.appendChild(document.createTextNode(", uploaded " + (data.duplicate_uploaded || "")));
    } else {
      resultCell.textContent = data.message || "Upload failed. Try again.";
    }
    tr.appendChild(nameCell);
    tr.appendChild(resultCell);
    tbody.appendChild(tr);
  }

  function uploadOne(file) {
    var body = new FormData();
    body.append("csrf_token", tokenInput ? tokenInput.value : "");
    body.append("file", file, file.name);
    return fetch(url, {
      method: "POST",
      body: body,
      headers: {
        "Accept": "application/json",
        "X-CSRFToken": tokenInput ? tokenInput.value : ""
      }
    }).then(function (response) {
      return response.json().catch(function () { return null; }).then(function (data) {
        if (!data || !data.message) {
          return {name: file.name, outcome: "refused", message: "Upload failed. Try again."};
        }
        return data;
      });
    }).catch(function () {
      return {name: file.name, outcome: "refused", message: "Upload failed. Try again."};
    });
  }

  function run(fileList) {
    var files = Array.prototype.slice.call(fileList || []);
    if (!files.length) return;
    results.hidden = false;
    tbody.textContent = "";
    var stored = 0;
    var refused = 0;
    summary.textContent = files.length + " selected: 0 stored, 0 refused";
    var chain = Promise.resolve();
    files.forEach(function (file) {
      chain = chain.then(function () {
        return uploadOne(file).then(function (data) {
          if (data.outcome === "stored") stored += 1;
          else refused += 1;
          addRow(data.name || file.name, data);
          summary.textContent = files.length + " selected: " + stored + " stored, " + refused + " refused";
          summary.setAttribute("data-done", String(stored + refused));
          if (stored > 0) {
            var empty = document.querySelector("p.empty");
            if (empty) empty.hidden = true;
          }
        });
      });
    });
  }

  form.addEventListener("submit", function (event) {
    if (!input.files || !input.files.length) return;
    event.preventDefault();
    run(input.files);
    input.value = "";
  });

  ["dragenter", "dragover"].forEach(function (name) {
    drop.addEventListener(name, function (event) {
      event.preventDefault();
      drop.classList.add("dragover");
    });
  });
  ["dragleave", "drop"].forEach(function (name) {
    drop.addEventListener(name, function (event) {
      event.preventDefault();
      drop.classList.remove("dragover");
    });
  });
  drop.addEventListener("drop", function (event) {
    if (event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files.length) {
      run(event.dataTransfer.files);
    }
  });
})();
