const uploadForm = document.getElementById("uploadForm");
const fileInput = document.getElementById("fileInput");
const uploadButton = document.getElementById("uploadButton");
const messageBox = document.getElementById("message");
const rowCount = document.getElementById("rowCount");
const columnCount = document.getElementById("columnCount");
const previewCount = document.getElementById("previewCount");
const fileName = document.getElementById("fileName");
const previewTable = document.getElementById("previewTable");
const historyTable = document.getElementById("historyTable");
const refreshHistory = document.getElementById("refreshHistory");
const analyzeButton = document.getElementById("analyzeButton");
const analysisResults = document.getElementById("analysisResults");
const cleanButton = document.getElementById("cleanButton");
const cleanResults = document.getElementById("cleanResults");
const cleanedPreviewSection = document.getElementById("cleanedPreviewSection");
const cleanedPreviewTable = document.getElementById("cleanedPreviewTable");
const missingStrategy = document.getElementById("missingStrategy");
const invalidStrategy = document.getElementById("invalidStrategy");
const removeDuplicates = document.getElementById("removeDuplicates");
const groupByColumn = document.getElementById("groupByColumn");
const aggregationType = document.getElementById("aggregationType");
const valueColumnField = document.getElementById("valueColumnField");
const valueColumn = document.getElementById("valueColumn");
const topN = document.getElementById("topN");
const aggregateButton = document.getElementById("aggregateButton");
const aggregateResults = document.getElementById("aggregateResults");
const reportButton = document.getElementById("reportButton");
const reportResults = document.getElementById("reportResults");
const noNumericColumnsNote = document.getElementById("noNumericColumnsNote");

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";

async function secureFetch(url, options = {}) {
    const method = String(options.method || "GET").toUpperCase();
    const headers = new Headers(options.headers || {});
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
        headers.set("X-CSRF-Token", csrfToken);
    }
    const response = await fetch(url, {
        ...options,
        headers,
        credentials: "same-origin",
    });
    if (response.status === 401) {
        window.location.assign("/login");
    }
    return response;
}

let currentFileId = null;

function showMessage(message, type = "success") {
    messageBox.textContent = message;
    messageBox.className = `message ${type}`;
}

function createCell(value, tagName = "td") {
    const cell = document.createElement(tagName);
    // textContent prevents values inside an uploaded file from being treated as HTML.
    cell.textContent = value === null || value === undefined ? "" : String(value);
    return cell;
}

function formatDate(value) {
    if (!value) return "";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString("vi-VN");
}

function addTextElement(parent, tagName, text, className = "") {
    const element = document.createElement(tagName);
    element.textContent = text;
    if (className) element.className = className;
    parent.appendChild(element);
    return element;
}

function makeTable(headers, rows) {
    const wrapper = document.createElement("div");
    wrapper.className = "table-wrapper";
    const table = document.createElement("table");
    const thead = table.createTHead();
    const headerRow = thead.insertRow();
    headers.forEach((header) => headerRow.appendChild(createCell(header, "th")));
    const tbody = table.createTBody();

    if (!rows.length) {
        const row = tbody.insertRow();
        const cell = row.insertCell();
        cell.colSpan = headers.length;
        cell.textContent = "Không phát hiện vấn đề ở mục này.";
    } else {
        rows.forEach((values) => {
            const row = tbody.insertRow();
            values.forEach((value) => row.appendChild(createCell(value)));
        });
    }
    wrapper.appendChild(table);
    return wrapper;
}

function renderDataIntoTable(table, columns, rows, emptyMessage = "Tệp chưa có dòng dữ liệu.") {
    table.replaceChildren();
    const thead = table.createTHead();
    const headerRow = thead.insertRow();
    columns.forEach((column) => headerRow.appendChild(createCell(column, "th")));

    const tbody = table.createTBody();
    if (!rows.length) {
        const row = tbody.insertRow();
        const cell = row.insertCell();
        cell.colSpan = Math.max(columns.length, 1);
        cell.textContent = emptyMessage;
        return;
    }

    rows.forEach((values) => {
        const row = tbody.insertRow();
        values.forEach((value) => row.appendChild(createCell(value)));
    });
}

function showPreview(data) {
    rowCount.textContent = data.total_rows;
    columnCount.textContent = data.total_columns;
    previewCount.textContent = data.preview_count;
    fileName.textContent = `Tệp: ${data.filename}`;
    renderDataIntoTable(previewTable, data.columns, data.rows);
}

function displayAnalysis(data) {
    analysisResults.replaceChildren();

    const summary = document.createElement("div");
    summary.className = "stats analysis-stats";
    const cards = [
        ["Ô thiếu", data.missing.total_missing_cells],
        ["Dòng thuộc nhóm trùng", data.duplicates.duplicate_rows_count],
        ["Ô sai định dạng", data.invalid.total_invalid_cells],
    ];
    cards.forEach(([label, value]) => {
        const card = document.createElement("div");
        card.className = "stat-box";
        addTextElement(card, "span", label);
        addTextElement(card, "strong", String(value));
        summary.appendChild(card);
    });
    analysisResults.appendChild(summary);

    addTextElement(analysisResults, "h3", "1. Dữ liệu thiếu");
    addTextElement(
        analysisResults,
        "p",
        `Tổng cộng ${data.missing.total_missing_cells} ô thiếu. Bảng bên dưới chỉ liệt kê cột có ô thiếu.`
    );
    analysisResults.appendChild(makeTable(
        ["Tên cột", "Số ô thiếu", "Tỷ lệ trên số dòng (%)"],
        data.missing.columns.map((item) => [item.column, item.count, item.percentage])
    ));

    addTextElement(analysisResults, "h3", "2. Dòng trùng lặp");
    addTextElement(
        analysisResults,
        "p",
        `Có ${data.duplicates.duplicate_rows_count} dòng thuộc nhóm trùng lặp; trong đó ${data.duplicates.duplicate_excess_count} dòng là bản sao dư thừa nếu giữ lại lần xuất hiện đầu tiên.`
    );
    analysisResults.appendChild(makeTable(
        ["Số dòng trong tệp gốc (có dòng tiêu đề)"],
        data.duplicates.sample_row_numbers.map((rowNumber) => [rowNumber])
    ));
    if (data.duplicates.duplicate_rows_count > data.duplicates.sample_row_numbers.length) {
        addTextElement(analysisResults, "p", `Chỉ hiển thị tối đa ${data.duplicates.sample_limit} số dòng mẫu.`, "note");
    }

    addTextElement(analysisResults, "h3", "3. Dữ liệu sai định dạng");
    const checked = data.invalid.checked_columns || [];
    if (checked.length) {
        addTextElement(
            analysisResults,
            "p",
            `Đã kiểm tra các cột có thể nhận diện quy tắc: ${checked.map((item) => `${item.column} (${item.rule})`).join(", ")}.`
        );
    } else {
        addTextElement(analysisResults, "p", "Chưa nhận diện được cột có quy tắc định dạng tự động từ tên cột.");
    }
    analysisResults.appendChild(makeTable(
        ["Tên cột", "Số ô sai định dạng"],
        data.invalid.by_column.map((item) => [item.column, item.count])
    ));
    analysisResults.appendChild(makeTable(
        ["Dòng", "Cột", "Giá trị", "Lý do"],
        data.invalid.samples.map((item) => [item.row_number, item.column, item.value, item.reason])
    ));
    if (data.invalid.total_invalid_cells > data.invalid.samples.length) {
        addTextElement(analysisResults, "p", `Chỉ hiển thị tối đa ${data.invalid.sample_limit} ô sai định dạng mẫu.`, "note");
    }

    addTextElement(analysisResults, "h3", "Lưu ý");
    const noteList = document.createElement("ul");
    (data.notes || []).forEach((note) => addTextElement(noteList, "li", note));
    analysisResults.appendChild(noteList);
}

function displayCleanResult(data) {
    cleanResults.replaceChildren();
    cleanedPreviewSection.hidden = false;

    const summary = data.summary;
    addTextElement(cleanResults, "h3", "Kết quả làm sạch");
    addTextElement(
        cleanResults,
        "p",
        `Tệp gốc: ${data.source_filename}. Tệp gốc không bị chỉnh sửa; kết quả được lưu thành một tệp Excel mới.`
    );

    const metrics = [
        ["Số dòng ban đầu", summary.original_rows],
        ["Số dòng sau làm sạch", summary.final_rows],
        ["Dòng trùng đã xóa", summary.removed_duplicate_rows],
        ["Dòng thiếu dữ liệu đã xóa", summary.removed_missing_rows],
        ["Dòng sai định dạng đã xóa", summary.removed_invalid_rows],
        ["Ô sai định dạng đổi thành trống", summary.invalid_cells_blank],
        ["Ô số được điền bằng trung vị", summary.filled_numeric_missing_cells],
    ];

    const metricsBox = document.createElement("div");
    metricsBox.className = "stats clean-stats";
    metrics.forEach(([label, value]) => {
        const card = document.createElement("div");
        card.className = "stat-box";
        addTextElement(card, "span", label);
        addTextElement(card, "strong", String(value));
        metricsBox.appendChild(card);
    });
    cleanResults.appendChild(metricsBox);

    const downloadRow = document.createElement("p");
    downloadRow.className = "download-row";
    const link = document.createElement("a");
    link.className = "download-link";
    link.href = data.download_url;
    link.textContent = "Tải tệp Excel đã làm sạch";
    link.setAttribute("download", "du_lieu_da_lam_sach.xlsx");
    downloadRow.appendChild(link);
    cleanResults.appendChild(downloadRow);

    if (summary.columns_without_numeric_median && summary.columns_without_numeric_median.length) {
        addTextElement(
            cleanResults,
            "p",
            `Không đủ giá trị số hợp lệ để tính trung vị cho: ${summary.columns_without_numeric_median.join(", ")}. Các ô thiếu ở những cột này vẫn được để trống.`,
            "note"
        );
    }

    addTextElement(cleanResults, "h3", "Các quy tắc đã áp dụng");
    const noteList = document.createElement("ul");
    (summary.notes || []).forEach((note) => addTextElement(noteList, "li", note));
    cleanResults.appendChild(noteList);

    renderDataIntoTable(
        cleanedPreviewTable,
        data.preview.columns,
        data.preview.rows,
        "Không còn dòng dữ liệu sau khi áp dụng các quy tắc."
    );
}

async function analyzeCurrentFile() {
    if (!currentFileId) {
        showMessage("Hãy tải lên hoặc chọn một tệp trong lịch sử trước.", "error");
        return;
    }

    analyzeButton.disabled = true;
    analyzeButton.textContent = "Đang phân tích...";
    try {
        const response = await secureFetch(`/api/files/${currentFileId}/analyze`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể phân tích dữ liệu.");
        displayAnalysis(data);
        showMessage(`Đã phân tích chất lượng dữ liệu của ${data.filename}.`, "success");
        document.getElementById("analysisSection").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        analyzeButton.disabled = !currentFileId;
        analyzeButton.textContent = "Phân tích dữ liệu đang xem";
    }
}

async function cleanCurrentFile() {
    if (!currentFileId) {
        showMessage("Hãy tải lên hoặc chọn một tệp trong lịch sử trước.", "error");
        return;
    }

    cleanButton.disabled = true;
    cleanButton.textContent = "Đang làm sạch...";
    cleanResults.replaceChildren();
    addTextElement(cleanResults, "p", "Đang áp dụng các quy tắc làm sạch và tạo tệp Excel mới...", "description");

    const options = {
        missing_strategy: missingStrategy.value,
        invalid_strategy: invalidStrategy.value,
        remove_duplicates: removeDuplicates.checked,
    };

    try {
        const response = await secureFetch(`/api/files/${currentFileId}/clean`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(options),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể làm sạch dữ liệu.");

        displayCleanResult(data);
        showMessage(`Đã tạo tệp Excel đã làm sạch từ ${data.source_filename}.`, "success");
        document.getElementById("cleanSection").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
        cleanResults.replaceChildren();
        addTextElement(cleanResults, "p", error.message, "message error");
        showMessage(error.message, "error");
    } finally {
        cleanButton.disabled = !currentFileId;
        cleanButton.textContent = "Làm sạch và tạo tệp Excel";
    }
}

function updateAggregationControls() {
    const isCount = aggregationType.value === "count";
    valueColumnField.hidden = isCount;
    valueColumn.disabled = isCount || valueColumn.options.length === 0;

    const hasGroupColumn = Boolean(groupByColumn.value);
    const hasRequiredValue = isCount || Boolean(valueColumn.value);
    const canAggregate = Boolean(currentFileId && hasGroupColumn && hasRequiredValue);
    aggregateButton.disabled = !canAggregate;
    reportButton.disabled = !canAggregate;
    noNumericColumnsNote.hidden = isCount || valueColumn.options.length > 0;
}

async function loadAggregationOptions(fileId) {
    try {
        const response = await secureFetch(`/api/files/${fileId}/aggregate-options`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể lấy danh sách cột.");

        groupByColumn.replaceChildren();
        data.columns.forEach((column) => {
            groupByColumn.appendChild(new Option(column, column));
        });
        groupByColumn.disabled = data.columns.length === 0;
        if (data.columns.length > 0) groupByColumn.value = data.columns[0];

        valueColumn.replaceChildren();
        data.numeric_columns.forEach((column) => {
            valueColumn.appendChild(new Option(column, column));
        });
        valueColumn.disabled = aggregationType.value === "count" || data.numeric_columns.length === 0;
        valueColumnField.hidden = aggregationType.value === "count";

        aggregationType.disabled = data.columns.length === 0;
        topN.disabled = data.columns.length === 0;
        aggregateResults.replaceChildren();
        addTextElement(
            aggregateResults,
            "p",
            `Đã nạp ${data.columns.length} cột của tệp ${data.filename}. Chọn cột nhóm và phép tính, sau đó nhấn “Tổng hợp và tạo biểu đồ”.`,
            "description"
        );
        updateAggregationControls();
    } catch (error) {
        aggregateButton.disabled = true;
        reportButton.disabled = true;
        aggregateResults.replaceChildren();
        addTextElement(aggregateResults, "p", error.message, "message error");
    }
}

function formatAggregateNumber(value) {
    if (value === null || value === undefined || value === "") return "Không có số liệu";
    const number = Number(value);
    if (!Number.isFinite(number)) return String(value);
    return new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 4 }).format(number);
}

function svgElement(name, attributes = {}, text = null) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    Object.entries(attributes).forEach(([key, value]) => node.setAttribute(key, String(value)));
    if (text !== null) node.textContent = String(text);
    return node;
}

function renderAggregateChart(items, metricLabel, groupLabel) {
    const width = 1000;
    const left = 285;
    const right = 855;
    const plotWidth = right - left;
    const top = 48;
    const rowHeight = 43;
    const height = top + Math.max(items.length, 1) * rowHeight + 48;
    const svg = svgElement("svg", {
        viewBox: `0 0 ${width} ${height}`,
        role: "img",
        "aria-label": `${metricLabel} theo ${groupLabel}`,
        class: "aggregate-chart",
        width,
        height,
    });

    svg.appendChild(svgElement("title", {}, `${metricLabel} theo ${groupLabel}`));
    svg.appendChild(svgElement("text", { x: 16, y: 25, class: "chart-heading" }, `${metricLabel} theo ${groupLabel}`));

    if (!items.length) {
        svg.appendChild(svgElement("text", { x: 18, y: 65, class: "chart-empty" }, "Không có dữ liệu để vẽ biểu đồ."));
        return svg;
    }

    const numericValues = items
        .map((item) => item.value === null ? null : Number(item.value))
        .filter((value) => value !== null && Number.isFinite(value));
    let minValue = Math.min(0, ...(numericValues.length ? numericValues : [0]));
    let maxValue = Math.max(0, ...(numericValues.length ? numericValues : [0]));
    if (maxValue === minValue) maxValue = minValue + 1;
    const range = maxValue - minValue;
    const scaleX = (value) => left + ((value - minValue) / range) * plotWidth;
    const zeroX = scaleX(0);
    const chartBottom = top + items.length * rowHeight;

    for (let tickIndex = 0; tickIndex <= 4; tickIndex += 1) {
        const tickValue = minValue + (range * tickIndex / 4);
        const x = scaleX(tickValue);
        svg.appendChild(svgElement("line", {
            x1: x, y1: top - 8, x2: x, y2: chartBottom,
            class: tickValue === 0 ? "chart-zero-line" : "chart-gridline",
        }));
        svg.appendChild(svgElement("text", {
            x, y: chartBottom + 23, "text-anchor": "middle", class: "chart-tick",
        }, formatAggregateNumber(tickValue)));
    }

    items.forEach((item, index) => {
        const y = top + index * rowHeight;
        const fullLabel = String(item.group ?? "");
        const label = fullLabel.length > 34 ? `${fullLabel.slice(0, 31)}…` : fullLabel;
        svg.appendChild(svgElement("text", {
            x: 16, y: y + 19, class: "chart-category",
        }, label));

        const title = svgElement("title", {}, `${fullLabel}: ${formatAggregateNumber(item.value)}`);
        if (item.value === null || !Number.isFinite(Number(item.value))) {
            svg.appendChild(svgElement("text", {
                x: right + 12, y: y + 19, class: "chart-value",
            }, "Không có số liệu"));
            return;
        }

        const number = Number(item.value);
        const endX = scaleX(number);
        const barX = Math.min(zeroX, endX);
        const barWidth = Math.max(Math.abs(endX - zeroX), number === 0 ? 1 : 2);
        const bar = svgElement("rect", {
            x: barX, y: y + 3, width: barWidth, height: 25, rx: 3, class: "chart-bar",
        });
        bar.appendChild(title);
        svg.appendChild(bar);

        const valueX = number < 0 ? Math.max(left - 8, endX - 8) : Math.min(width - 8, endX + 8);
        svg.appendChild(svgElement("text", {
            x: valueX,
            y: y + 20,
            "text-anchor": number < 0 ? "end" : "start",
            class: "chart-value",
        }, formatAggregateNumber(number)));
    });

    return svg;
}

function displayAggregateResult(data) {
    aggregateResults.replaceChildren();
    addTextElement(aggregateResults, "h3", "Kết quả tổng hợp");
    addTextElement(
        aggregateResults,
        "p",
        `Tệp: ${data.filename}. Nhóm theo cột “${data.group_by}”; phép tính: ${data.metric_label}${data.value_column ? ` của cột “${data.value_column}”` : ""}.`,
        "description"
    );

    const metricsBox = document.createElement("div");
    metricsBox.className = "stats aggregate-stats";
    const metrics = [
        ["Tổng số dòng trong tệp", data.total_rows],
        ["Số nhóm được tìm thấy", data.total_groups],
        ["Số nhóm đang hiển thị", data.groups_returned],
    ];
    if (data.aggregation !== "count") {
        metrics.push(["Ô không thể tính số bị bỏ qua", data.excluded_values]);
    }
    metrics.forEach(([label, value]) => {
        const card = document.createElement("div");
        card.className = "stat-box";
        addTextElement(card, "span", label);
        addTextElement(card, "strong", String(value));
        metricsBox.appendChild(card);
    });
    aggregateResults.appendChild(metricsBox);

    aggregateResults.appendChild(renderAggregateChart(data.data, data.metric_label, data.group_by));
    addTextElement(aggregateResults, "h3", "Bảng số liệu tổng hợp");
    aggregateResults.appendChild(makeTable(
        ["Nhóm", data.metric_label, "Số dòng trong nhóm", "Số giá trị số hợp lệ"],
        data.data.map((item) => [
            item.group,
            formatAggregateNumber(item.value),
            item.row_count,
            item.valid_value_count,
        ])
    ));

    addTextElement(aggregateResults, "h3", "Lưu ý");
    const notes = document.createElement("ul");
    (data.notes || []).forEach((note) => addTextElement(notes, "li", note));
    aggregateResults.appendChild(notes);
}

async function aggregateCurrentFile() {
    if (!currentFileId) {
        showMessage("Hãy tải lên hoặc chọn một tệp trong lịch sử trước.", "error");
        return;
    }
    if (aggregationType.value !== "count" && !valueColumn.value) {
        showMessage("Hãy chọn cột số cần tính.", "error");
        return;
    }

    aggregateButton.disabled = true;
    aggregateButton.textContent = "Đang tổng hợp...";
    try {
        const options = {
            group_by: groupByColumn.value,
            aggregation: aggregationType.value,
            value_column: aggregationType.value === "count" ? null : valueColumn.value,
            top_n: Number(topN.value),
        };
        const response = await secureFetch(`/api/files/${currentFileId}/aggregate`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(options),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể tổng hợp dữ liệu.");
        displayAggregateResult(data);
        showMessage(`Đã tổng hợp ${data.filename} thành ${data.groups_returned} nhóm hiển thị.`, "success");
        document.getElementById("aggregationSection").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
        aggregateResults.replaceChildren();
        addTextElement(aggregateResults, "p", error.message, "message error");
        showMessage(error.message, "error");
    } finally {
        aggregateButton.textContent = "Tổng hợp và tạo biểu đồ";
        updateAggregationControls();
    }
}

async function createStatisticsReport() {
    if (!currentFileId) {
        showMessage("Hãy tải lên hoặc chọn một tệp trong lịch sử trước.", "error");
        return;
    }
    if (aggregationType.value !== "count" && !valueColumn.value) {
        showMessage("Hãy chọn cột số cần tính trước khi xuất báo cáo.", "error");
        return;
    }

    reportButton.disabled = true;
    reportButton.textContent = "Đang tạo báo cáo...";
    reportResults.replaceChildren();
    addTextElement(reportResults, "p", "Đang tổng hợp số liệu, kiểm tra chất lượng và tạo workbook Excel...", "description");

    const options = {
        group_by: groupByColumn.value,
        aggregation: aggregationType.value,
        value_column: aggregationType.value === "count" ? null : valueColumn.value,
        top_n: Number(topN.value),
    };

    try {
        const response = await secureFetch(`/api/files/${currentFileId}/report`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(options),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || "Không thể tạo báo cáo Excel.");

        reportResults.replaceChildren();
        addTextElement(reportResults, "h3", "Đã tạo báo cáo thành công");
        addTextElement(
            reportResults,
            "p",
            `Tệp nguồn: ${data.source_filename}. Báo cáo gồm ${data.sheets.length} trang tính. Dữ liệu gốc không bị thay đổi.`,
            "description"
        );

        const summary = data.summary;
        const metricsBox = document.createElement("div");
        metricsBox.className = "stats report-stats";
        const metrics = [
            ["Dòng nguồn", summary.source_rows],
            ["Cột nguồn", summary.source_columns],
            ["Ô thiếu", summary.missing_cells],
            ["Bản sao dư thừa", summary.duplicate_excess_rows],
            ["Ô sai định dạng", summary.invalid_cells],
            ["Nhóm trong báo cáo", summary.groups_in_report],
        ];
        metrics.forEach(([label, value]) => {
            const card = document.createElement("div");
            card.className = "stat-box";
            addTextElement(card, "span", label);
            addTextElement(card, "strong", String(value));
            metricsBox.appendChild(card);
        });
        reportResults.appendChild(metricsBox);

        const downloadRow = document.createElement("p");
        downloadRow.className = "download-row";
        const link = document.createElement("a");
        link.className = "download-link";
        link.href = data.download_url;
        link.textContent = "Tải xuống báo cáo thống kê Excel";
        link.setAttribute("download", "bao_cao_thong_ke_do_an_2.xlsx");
        downloadRow.appendChild(link);
        reportResults.appendChild(downloadRow);

        addTextElement(reportResults, "h3", "Các trang tính có trong báo cáo");
        const sheetList = document.createElement("ul");
        const sheetDescriptions = {
            "Tong_quan": "Thông tin tệp, các chỉ số chất lượng và tóm tắt phục vụ báo cáo.",
            "Bang_tong_hop": "Bảng kết quả tổng hợp cùng biểu đồ cột Excel.",
            "Du_lieu_goc": "Toàn bộ dữ liệu nguồn đã tải lên.",
            "Chat_luong_du_lieu": "Thống kê ô thiếu, dòng trùng và ví dụ giá trị sai định dạng.",
            "Goi_y_bao_cao": "Bản nháp nội dung và giới hạn cần nêu trong báo cáo đồ án.",
        };
        data.sheets.forEach((sheetName) => {
            addTextElement(sheetList, "li", `${sheetName}: ${sheetDescriptions[sheetName] || "Trang tính của báo cáo."}`);
        });
        reportResults.appendChild(sheetList);
        showMessage(`Đã tạo báo cáo Excel cho ${data.source_filename}.`, "success");
        document.getElementById("reportSection").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
        reportResults.replaceChildren();
        addTextElement(reportResults, "p", error.message, "message error");
        showMessage(error.message, "error");
    } finally {
        reportButton.textContent = "Xuất báo cáo thống kê Excel";
        updateAggregationControls();
    }
}

async function loadPreview(fileId) {
    currentFileId = fileId;
    reportResults.replaceChildren();
    addTextElement(reportResults, "p", "Đã chọn tệp. Chọn cấu hình tổng hợp ở mục 6 rồi nhấn xuất báo cáo.", "description");
    reportButton.disabled = true;
    analyzeButton.disabled = false;
    cleanButton.disabled = false;
    analysisResults.replaceChildren();
    addTextElement(
        analysisResults,
        "p",
        "Đã chọn tệp. Nhấn “Phân tích dữ liệu đang xem” để kiểm tra chất lượng.",
        "description"
    );
    cleanResults.replaceChildren();
    addTextElement(
        cleanResults,
        "p",
        "Đã chọn tệp. Chọn cách xử lý rồi nhấn “Làm sạch và tạo tệp Excel”.",
        "description"
    );
    cleanedPreviewSection.hidden = true;

    const response = await secureFetch(`/api/files/${fileId}/preview`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Không thể xem trước dữ liệu.");
    showPreview(data);
    await loadAggregationOptions(fileId);
}

async function loadHistory() {
    const response = await secureFetch("/api/files");
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Không thể tải lịch sử.");

    const oldBody = historyTable.tBodies[0];
    if (oldBody) oldBody.remove();
    const tbody = historyTable.createTBody();

    if (data.files.length === 0) {
        const row = tbody.insertRow();
        const cell = row.insertCell();
        cell.colSpan = 7;
        cell.textContent = "Chưa có dữ liệu lịch sử.";
        return;
    }

    data.files.forEach((file) => {
        const row = tbody.insertRow();
        row.appendChild(createCell(file.id));
        row.appendChild(createCell(file.original_name));
        row.appendChild(createCell(file.file_type));
        row.appendChild(createCell(file.row_count));
        row.appendChild(createCell(file.column_count));
        row.appendChild(createCell(formatDate(file.uploaded_at)));

        const actionCell = row.insertCell();
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = "Xem dữ liệu";
        button.addEventListener("click", async () => {
            try {
                await loadPreview(file.id);
                previewTable.scrollIntoView({ behavior: "smooth", block: "start" });
            } catch (error) {
                showMessage(error.message, "error");
            }
        });
        actionCell.appendChild(button);
    });
}

uploadForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const file = fileInput.files[0];
    if (!file) {
        showMessage("Vui lòng chọn một tệp.", "error");
        return;
    }

    const allowedExtensions = [".xlsx", ".xls", ".csv"];
    const lowerName = file.name.toLowerCase();
    if (!allowedExtensions.some((ext) => lowerName.endsWith(ext))) {
        showMessage("Chỉ chấp nhận tệp .xlsx, .xls hoặc .csv.", "error");
        return;
    }
    if (file.size > 10 * 1024 * 1024) {
        showMessage("Tệp không được vượt quá 10 MB.", "error");
        return;
    }

    const formData = new FormData();
    formData.append("file", file);
    uploadButton.disabled = true;
    uploadButton.textContent = "Đang xử lý...";
    showMessage("Đang tải và kiểm tra dữ liệu...");

    try {
        const response = await secureFetch("/api/upload", { method: "POST", body: formData });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || "Tải tệp thất bại.");

        await loadPreview(result.file_id);
        await loadHistory();
        showMessage(
            `Tải thành công: ${result.filename}. Có ${result.row_count} dòng và ${result.column_count} cột.`,
            "success"
        );
    } catch (error) {
        showMessage(error.message, "error");
    } finally {
        uploadButton.disabled = false;
        uploadButton.textContent = "Tải lên và xem dữ liệu";
    }
});

refreshHistory.addEventListener("click", async () => {
    try {
        await loadHistory();
        showMessage("Đã cập nhật lịch sử.", "success");
    } catch (error) {
        showMessage(error.message, "error");
    }
});

analyzeButton.addEventListener("click", analyzeCurrentFile);
cleanButton.addEventListener("click", cleanCurrentFile);
aggregateButton.addEventListener("click", aggregateCurrentFile);
reportButton.addEventListener("click", createStatisticsReport);
aggregationType.addEventListener("change", updateAggregationControls);
groupByColumn.addEventListener("change", updateAggregationControls);
valueColumn.addEventListener("change", updateAggregationControls);

loadHistory().catch((error) => showMessage(error.message, "error"));


// Giai đoạn 6: trạng thái kết nối backend hiển thị trên giao diện.
async function checkBackendStatus() {
    const status = document.getElementById("backendStatus");
    const statusText = document.getElementById("backendStatusText");
    if (!status || !statusText) return;

    try {
        const response = await secureFetch("/api/health", { cache: "no-store" });
        if (!response.ok) throw new Error("Backend không phản hồi bình thường.");
        const result = await response.json();
        if (result.status !== "ok") throw new Error("Trạng thái backend không hợp lệ.");
        status.classList.remove("offline");
        status.classList.add("online");
        statusText.textContent = "Backend đang hoạt động";
    } catch (_) {
        status.classList.remove("online");
        status.classList.add("offline");
        statusText.textContent = "Không kết nối được backend";
    }
}

checkBackendStatus();
