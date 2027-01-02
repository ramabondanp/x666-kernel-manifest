// SPDX-License-Identifier: GPL-2.0-only
/*
 * Port Type-C tiruan untuk VM. Driver MediaTek yang memakainya adalah driver
 * asli dari image HP. Modul ini tidak pernah dikemas.
 */
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/platform_device.h>
#include <linux/workqueue.h>

#include "inc/tcpci.h"

static struct tcpc_device *port;
static struct delayed_work plug;
static bool attached;

static struct tcpc_ops port_ops;
static struct tcpc_desc port_desc = { .name = "type_c_port0" };

/* Charger PD dengan kontrak awal 9 V. Papan X666 hanya boleh meminta 5 V. */
static const u32 pdos[] = {
	(5000 / 50) << 10 | 3000 / 10,
	(9000 / 50) << 10 | 2000 / 10,
};

static void set_contract(bool on)
{
	struct pe_data *pe = &port->pd_port.pe_data;

	mutex_lock(&port->pd_port.pd_lock);
	memcpy(pe->remote_src_cap.pdos, pdos, sizeof(pdos));
	pe->remote_src_cap.nr = on ? ARRAY_SIZE(pdos) : 0;
	pe->selected_cap = on ? 2 : 0;
	mutex_unlock(&port->pd_port.pd_lock);
}

static void notify_contract(bool on)
{
	struct tcp_notify noti = {};

	set_contract(on);
	noti.pd_state.connected = on ? PD_CONNECT_PE_READY_SNK : PD_CONNECT_NONE;
	srcu_notifier_call_chain(&port->evt_nh[TCP_NOTIFY_IDX_USB],
				 TCP_NOTIFY_PD_STATE, &noti);
}

/* Kabel pertama ke komputer, kabel kedua ke charger PD. */
static void plug_work(struct work_struct *work)
{
	struct tcp_notify noti = {};
	static int step;

	noti.typec_state.old_state = attached ? TYPEC_ATTACHED_SNK : TYPEC_UNATTACHED;
	attached = !attached;
	noti.typec_state.new_state = attached ? TYPEC_ATTACHED_SNK : TYPEC_UNATTACHED;
	pr_info("typec-vm: kabel %s\n", attached ? "dipasang" : "dicabut");
	srcu_notifier_call_chain(&port->evt_nh[TCP_NOTIFY_IDX_USB],
				 TCP_NOTIFY_TYPEC_STATE, &noti);
	if (step >= 2)
		notify_contract(attached);
	if (++step < 4)
		schedule_delayed_work(&plug, (step == 3 ? 3 : 1) * HZ);
}

static int typec_vm_probe(struct platform_device *pdev)
{
	port = tcpc_device_register(&pdev->dev, &port_desc, &port_ops, NULL);
	if (IS_ERR_OR_NULL(port))
		return -ENODEV;
	INIT_DELAYED_WORK(&plug, plug_work);
	schedule_delayed_work(&plug, HZ);
	return 0;
}

static const struct of_device_id ids[] = { { .compatible = "x666,typec-vm" }, {} };

static struct platform_driver typec_vm = {
	.probe = typec_vm_probe,
	.driver = { .name = "typec-vm", .of_match_table = ids, .suppress_bind_attrs = true },
};
module_driver(typec_vm, platform_driver_register, platform_driver_unregister);

MODULE_DESCRIPTION("X666 VM Type-C port");
MODULE_LICENSE("GPL");
