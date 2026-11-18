// Copyright (c) 2026, IT Team - TIQN and contributors
// For license information, please see license.txt

frappe.ui.form.on("TIQN Zalo Role Map", {
	refresh(frm) {
		add_zalo_chat_button(frm);
		show_zalo_avatar(frm);
	},
});

// "Chat on Zalo PC" (toolbar): opens zalo://conversation?phone=<0xxx> in Zalo PC.
// Same as TIQN Portal Account.
function add_zalo_chat_button(frm) {
	const digits = (frm.doc.phone || "").replace(/\D/g, "");
	const phone = digits.startsWith("84") && digits.length === 11 ? `0${digits.slice(2)}` : digits;
	if (!phone || frm.is_new()) return;
	frm.add_custom_button(__("Chat on Zalo PC"), () => {
		window.location.href = `zalo://conversation?phone=${encodeURIComponent(phone)}`;
	}).attr("title", __("Opens Zalo PC (must be installed and signed in)."));
}

// Small Zalo profile picture under the Zalo Avatar field, so a manager can tell who this is.
function show_zalo_avatar(frm) {
	const field = frm.fields_dict.zalo_avatar;
	if (!field) return;
	field.$wrapper.find(".tiqn-zalo-avatar").remove();
	const url = frm.doc.zalo_avatar || "";
	if (!url.startsWith("https://")) return;
	$("<img class='tiqn-zalo-avatar'>")
		.attr({ src: url, alt: frm.doc.zalo_name || "" })
		.css({ width: 64, height: 64, borderRadius: "50%", objectFit: "cover", marginTop: 6 })
		.appendTo(field.$wrapper);
}
