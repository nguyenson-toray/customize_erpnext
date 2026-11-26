// Print Settings > "Print the PDF" loads the PDF into a hidden iframe and calls print() on it.
// Chrome/Edge on Android cannot do this and show "Could not prepare the PDF for printing".
// On Android only, use Frappe's standard /printview route, which opens the browser print dialog
// in one tap. Print formats used on tablets should set @page size/margins in their CSS.
// Chrome's "Desktop site" mode on a tablet reports "X11; Linux x86_64" instead of Android, so a
// Linux user agent on a touch screen counts as Android too (no desktop Linux touch PCs here).
(() => {
	const ua = navigator.userAgent;
	const is_android =
		/Android/i.test(ua) ||
		navigator.userAgentData?.platform === "Android" ||
		(/Linux/i.test(ua) && !/Windows|Macintosh|CrOS/i.test(ua) && navigator.maxTouchPoints > 0);
	if (!is_android) return;

	frappe.ui.form.PrintView.prototype.print_pdf = function () {
		this.render_page("/printview?", true);
	};
})();
