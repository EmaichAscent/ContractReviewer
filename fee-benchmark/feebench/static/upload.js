/* Library upload: one request per file so one refusal does not stop the batch.
   Drag-and-drop and the file picker both use LibraryUploader. After a batch
   stores at least one file, the same page's file list and count are replaced
   from a fresh GET of this library URL (filters and page stay as they are).
   No browser storage, no navigation, no inline handlers. */
class LibraryUploader {
  constructor(form) {
    this.form = form;
    this.doc = form.ownerDocument;
    this.input = this.doc.getElementById("file-input");
    this.drop = this.doc.getElementById("dropzone");
    this.results = this.doc.getElementById("upload-results");
    this.summary = this.doc.getElementById("upload-summary");
    this.tbody = this.results.querySelector("tbody");
    this.tokenInput = form.querySelector('input[name="csrf_token"]');
    this.url = form.getAttribute("data-api");
    this.refreshGeneration = 0;
  }

  listen() {
    this.form.addEventListener("submit", (event) => {
      if (!this.input.files || !this.input.files.length) return;
      event.preventDefault();
      this.run(this.input.files);
      this.input.value = "";
    });
    ["dragenter", "dragover"].forEach((name) => {
      this.drop.addEventListener(name, (event) => {
        event.preventDefault();
        this.drop.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((name) => {
      this.drop.addEventListener(name, (event) => {
        event.preventDefault();
        this.drop.classList.remove("dragover");
      });
    });
    this.drop.addEventListener("drop", (event) => {
      if (event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files.length) {
        this.run(event.dataTransfer.files);
      }
    });
  }

  addRow(fileName, data) {
    var tr = this.doc.createElement("tr");
    var nameCell = this.doc.createElement("td");
    nameCell.textContent = fileName;
    var resultCell = this.doc.createElement("td");
    if (data.duplicate_of_url) {
      resultCell.appendChild(this.doc.createTextNode("Duplicate of "));
      var link = this.doc.createElement("a");
      link.href = data.duplicate_of_url;
      link.textContent = data.duplicate_of_name || "";
      resultCell.appendChild(link);
      resultCell.appendChild(this.doc.createTextNode(", uploaded " + (data.duplicate_uploaded || "")));
    } else {
      resultCell.textContent = data.message || "Upload failed. Try again.";
    }
    tr.appendChild(nameCell);
    tr.appendChild(resultCell);
    this.tbody.appendChild(tr);
  }

  uploadOne(file) {
    var body = new FormData();
    var token = this.tokenInput ? this.tokenInput.value : "";
    body.append("csrf_token", token);
    body.append("file", file, file.name);
    return window.fetch(this.url, {
      method: "POST",
      body: body,
      headers: {
        "Accept": "application/json",
        "X-CSRFToken": token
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

  libraryUrl() {
    return window.location.pathname + window.location.search;
  }

  replaceRegion(parsed, id) {
    var next = parsed.getElementById(id);
    var current = this.doc.getElementById(id);
    if (!next || !current) return false;
    current.replaceWith(this.doc.importNode(next, true));
    return true;
  }

  applyListing(html) {
    if (!html || !window.DOMParser) return false;
    var parsed = new DOMParser().parseFromString(html, "text/html");
    var count = this.replaceRegion(parsed, "library-count");
    var rows = this.replaceRegion(parsed, "library-rows");
    return count || rows;
  }

  refreshListing() {
    var generation = ++this.refreshGeneration;
    if (!window.DOMParser) return Promise.resolve(false);
    return window.fetch(this.libraryUrl(), {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers: {"Accept": "text/html"}
    }).then((response) => {
      if (!response.ok) return null;
      return response.text();
    }).then((html) => {
      if (generation !== this.refreshGeneration) return false;
      return this.applyListing(html);
    }).catch(function () {
      return false;
    });
  }

  run(fileList) {
    var files = Array.prototype.slice.call(fileList || []);
    if (!files.length) return Promise.resolve();
    this.results.hidden = false;
    this.tbody.textContent = "";
    var stored = 0;
    var refused = 0;
    this.summary.textContent = files.length + " selected: 0 stored, 0 refused";
    var chain = Promise.resolve();
    files.forEach((file) => {
      chain = chain.then(() => {
        return this.uploadOne(file).then((data) => {
          if (data.outcome === "stored") stored += 1;
          else refused += 1;
          this.addRow(data.name || file.name, data);
          this.summary.textContent = files.length + " selected: " + stored + " stored, " + refused + " refused";
          this.summary.setAttribute("data-done", String(stored + refused));
        });
      });
    });
    return chain.then(() => {
      if (stored > 0) return this.refreshListing();
    });
  }
}

(function () {
  var form = document.getElementById("upload-form");
  if (!form || !window.fetch) return;
  new LibraryUploader(form).listen();
})();
