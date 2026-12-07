"""Regulation M-D Tensor Mechanics & Multi-Regulation DuckDB Isolation Tests."""
from __future__ import annotations

import unittest

import numpy as np

from engine.damage_calc.bridge import (
    CalcFieldSpec,
    CalcMoveSpec,
    CalcPokemonSpec,
    DamageCalcRequest,
    get_champions_calc,
)
from engine.db_registry import get_registry, use_regulation
from engine.vgc_tensor_core.attack_cascade import execute_attack_cascade
from engine.vgc_tensor_core.compiler import ShowdownTensorCompiler
from engine.vgc_tensor_core.logic_engine import (
    CHOICE_SWITCH_BENCH1,
    LogicalConstraintEngine,
)
from engine.vgc_tensor_core.phases_pre_attack import (
    SLOT_TRAINER_1_A,
    SLOT_TRAINER_1_B,
    SLOT_TRAINER_1_BENCH1,
    SLOT_TRAINER_1_BENCH2,
    SLOT_TRAINER_2_A,
    SLOT_TRAINER_2_B,
    execute_pre_attack_phases,
    resolve_turn_zero_lead_entry,
)
from engine.vgc_tensor_core.schema_and_tables import (
    AbilityID,
    FieldOpID,
    MonIdx,
    MoveIdx,
)


def _sample_battle_roster(tatsu_species: str = "Tatsugiri", opp_a_species: str = "Incineroar") -> list:
    dead_filler = {
        "species": "Incineroar",
        "ability": "Intimidate",
        "item": "None",
        "types": ["Fire", "Dark"],
        "hp_cur": 0,
        "hp_max": 200,
        "stats": {"atk": 135, "def": 110, "spa": 90, "spd": 110, "spe": 80},
        "moves": ["Protect", "Fake Out", "Flare Blitz", "Parting Shot"],
    }
    return [
        # 0: trainer_1_a
        {
            "species": "Dondozo",
            "ability": "Unaware",
            "item": "Leftovers",
            "types": ["Water"],
            "hp_cur": 257,
            "hp_max": 257,
            "stats": {"atk": 152, "def": 136, "spa": 76, "spd": 96, "spe": 55},
            "moves": [
                {"name": "Wave Crash", "type": "Water", "category": "Physical", "bp": 120, "acc": 100, "target": "normal"},
                {"name": "Order Up", "type": "Dragon", "category": "Physical", "bp": 80, "acc": 100, "target": "normal"},
                {"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"},
                {"name": "Earthquake", "type": "Ground", "category": "Physical", "bp": 100, "acc": 100, "target": "allAdjacent"},
            ],
        },
        # 1: trainer_1_b
        {
            "species": tatsu_species,
            "ability": "Commander",
            "item": "Focus Sash",
            "types": ["Dragon", "Water"],
            "hp_cur": 144,
            "hp_max": 144,
            "stats": {"atk": 63, "def": 80, "spa": 172, "spd": 115, "spe": 147},
            "moves": [
                {"name": "Draco Meteor", "type": "Dragon", "category": "Special", "bp": 130, "acc": 90, "target": "normal"},
                {"name": "Muddy Water", "type": "Water", "category": "Special", "bp": 90, "acc": 85, "target": "allAdjacentFoes"},
                {"name": "Icy Wind", "type": "Ice", "category": "Special", "bp": 55, "acc": 95, "target": "allAdjacentFoes"},
                {"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"},
            ],
        },
        # 2: trainer_1_bench1
        {
            "species": "Garchomp",
            "ability": "Rough Skin",
            "item": "Clear Amulet",
            "types": ["Dragon", "Ground"],
            "hp_cur": 184,
            "hp_max": 184,
            "stats": {"atk": 182, "def": 115, "spa": 90, "spd": 105, "spe": 169},
            "moves": ["Earthquake", "Dragon Claw", "Rock Slide", "Protect"],
        },
        # 3: trainer_1_bench2
        dict(dead_filler),
        # 4: trainer_2_a
        {
            "species": opp_a_species,
            "ability": "Intimidate",
            "item": "Safety Goggles",
            "types": ["Fire", "Dark"],
            "hp_cur": 202,
            "hp_max": 202,
            "stats": {"atk": 135, "def": 110, "spa": 90, "spd": 156, "spe": 80},
            "moves": [
                {"name": "Fake Out", "type": "Normal", "category": "Physical", "bp": 40, "acc": 100, "priority": 3, "target": "normal"},
                {"name": "Flare Blitz", "type": "Fire", "category": "Physical", "bp": 120, "acc": 100, "target": "normal"},
                {"name": "Heat Wave", "type": "Fire", "category": "Special", "bp": 95, "acc": 90, "target": "allAdjacentFoes"},
                {"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"},
            ],
        },
        # 5: trainer_2_b
        {
            "species": "Zapdos",
            "ability": "Static",
            "item": "Sitrus Berry",
            "types": ["Electric", "Flying"],
            "hp_cur": 197,
            "hp_max": 197,
            "stats": {"atk": 85, "def": 105, "spa": 160, "spd": 110, "spe": 152},
            "moves": [
                {"name": "Thunderbolt", "type": "Electric", "category": "Special", "bp": 90, "acc": 100, "target": "normal"},
                {"name": "Discharge", "type": "Electric", "category": "Special", "bp": 80, "acc": 100, "target": "allAdjacent"},
                {"name": "Heat Wave", "type": "Fire", "category": "Special", "bp": 95, "acc": 90, "target": "allAdjacentFoes"},
                {"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"},
            ],
        },
        # 6: trainer_2_bench1
        dict(dead_filler),
        # 7: trainer_2_bench2
        dict(dead_filler),
    ]


class TestRegMdMechanicsAndIsolation(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.compiler = ShowdownTensorCompiler(backend="torch", device="cpu")
        cls.logic = LogicalConstraintEngine(tables=cls.compiler.tables)

    def test_01_commander_lead_pairing_omniboost_and_lockout(self) -> None:
        """Commander grants Dondozo +2 omniboost, sets COMMANDING_FLAG on Tatsugiri, and locks switching."""
        import torch

        state = self.compiler.compile_battle_state(_sample_battle_roster("Tatsugiri-Droopy"), field_spec={})
        self.assertEqual(float(state.roster_tensor[SLOT_TRAINER_1_A, MonIdx.COMMANDED_FORM]), -1.0)
        self.assertEqual(float(state.roster_tensor[SLOT_TRAINER_1_B, MonIdx.COMMANDED_FORM]), 2.0)

        F_out, P_out = resolve_turn_zero_lead_entry(
            state.field_tensor,
            state.roster_tensor,
            tables=self.compiler.tables,
        )
        self.assertEqual(float(P_out[SLOT_TRAINER_1_B, MonIdx.COMMANDING_FLAG]), 1.0)
        self.assertEqual(float(P_out[SLOT_TRAINER_1_A, MonIdx.COMMANDED_FORM]), 2.0)

        # Incineroar leads with Intimidate (-1 Atk), so +2 Commander Atk + (-1) Intimidate = +1 Atk
        self.assertEqual(float(P_out[SLOT_TRAINER_1_A, MonIdx.BOOST_ATK]), 1.0)
        for boost_col in (
            MonIdx.BOOST_DEF,
            MonIdx.BOOST_SPA,
            MonIdx.BOOST_SPD,
            MonIdx.BOOST_SPE,
        ):
            self.assertEqual(float(P_out[SLOT_TRAINER_1_A, boost_col]), 2.0)

        # Tatsugiri is locked to pass (action 0 only); commanded Dondozo cannot switch
        f_np = F_out.cpu().numpy()
        p_np = P_out.cpu().numpy()
        m_np = state.moves_tensor.cpu().numpy()
        valid_tatsu, _, _, _ = self.logic._compute_slot_26_constraints_numpy(
            f_np,
            p_np,
            m_np,
            SLOT_TRAINER_1_B,
            SLOT_TRAINER_1_A,
            SLOT_TRAINER_2_A,
            SLOT_TRAINER_2_B,
            SLOT_TRAINER_1_BENCH1,
            SLOT_TRAINER_1_BENCH2,
            0.0,
        )
        self.assertEqual(float(valid_tatsu[0]), 1.0)
        self.assertEqual(float(np.sum(valid_tatsu)), 1.0)

        valid_dozo, _, _, _ = self.logic._compute_slot_26_constraints_numpy(
            f_np,
            p_np,
            m_np,
            SLOT_TRAINER_1_A,
            SLOT_TRAINER_1_B,
            SLOT_TRAINER_2_A,
            SLOT_TRAINER_2_B,
            SLOT_TRAINER_1_BENCH1,
            SLOT_TRAINER_1_BENCH2,
            0.0,
        )
        self.assertEqual(float(valid_dozo[CHOICE_SWITCH_BENCH1]), 0.0)

        # Also check Torch pre-attack blocks Dondozo from switching out voluntarily
        t1_c = torch.tensor([[CHOICE_SWITCH_BENCH1, 0]], dtype=torch.long)
        t2_c = torch.tensor([[0, 0]], dtype=torch.long)
        res = execute_pre_attack_phases(
            F_out,
            P_out,
            state.moves_tensor,
            t1_c,
            t2_c,
            tables=self.compiler.tables,
        )
        self.assertEqual(float(res.switched_mask[0, 0, 0]), 0.0)
        self.assertEqual(float(res.P[0, 0, SLOT_TRAINER_1_A, MonIdx.ABILITY_ID]), float(AbilityID.UNAWARE))

    def test_02_commander_untargetable_redirection_and_order_up(self) -> None:
        """Foe single-target moves aimed at Tatsugiri redirect to Dondozo, spread ignores Tatsugiri, and Order Up boosts."""
        import torch

        state = self.compiler.compile_battle_state(_sample_battle_roster("Tatsugiri-Stretchy"), field_spec={})
        F_lead, P_lead = resolve_turn_zero_lead_entry(
            state.field_tensor,
            state.roster_tensor,
            tables=self.compiler.tables,
        )

        # Choice encoding: choice = target_code * 4 + move_idx
        # Dondozo (t1_a): Move 1 (Order Up) targeting Opp A (target_code=0 -> choice 1)
        # Tatsugiri (t1_b): Commanding (passes via choice 0)
        # Incineroar (t2_a): Move 2 (Heat Wave) -> choice 2
        # Zapdos (t2_b): Move 0 (Thunderbolt) targeting Trainer1 Slot B / Tatsugiri (target_code=1 -> choice 4)
        t1_c = torch.tensor([[1, 0]], dtype=torch.long)
        t2_c = torch.tensor([[2, 4]], dtype=torch.long)
        pre = execute_pre_attack_phases(
            F_lead,
            P_lead,
            state.moves_tensor,
            t1_c,
            t2_c,
            tables=self.compiler.tables,
        )
        self.assertEqual(
            float(torch.round(state.moves_tensor[SLOT_TRAINER_1_A, 1, MoveIdx.FIELD_OP_ID])),
            float(FieldOpID.ORDER_UP),
        )
        res = execute_attack_cascade(
            F_lead,
            P_lead,
            state.moves_tensor,
            t1_c,
            t2_c,
            pre,
            self.compiler.tables,
            num_mc_samples=4,
            rng_seed=42,
        )

        tatsu_hp_after = float(res.P[0, 0, :, SLOT_TRAINER_1_B, MonIdx.HP_CUR].mean())
        dozo_hp_after = float(res.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.HP_CUR].mean())
        dozo_hp_init = float(P_lead[SLOT_TRAINER_1_A, MonIdx.HP_CUR])

        # Tatsugiri took zero damage despite spread Heat Wave + Thunderbolt targeted at slot B!
        self.assertEqual(tatsu_hp_after, float(P_lead[SLOT_TRAINER_1_B, MonIdx.HP_CUR]))
        # Redirected Thunderbolt + Heat Wave damaged Dondozo instead
        self.assertLess(dozo_hp_after, dozo_hp_init)
        # Dondozo used Order Up with Stretchy Tatsugiri -> Speed boost went from +2 to +3!
        dozo_spe_boost = float(res.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.BOOST_SPE].max())
        self.assertEqual(dozo_spe_boost, 3.0)

    def test_03_multi_regulation_duckdb_isolation_and_calc_fallback(self) -> None:
        """Verify reg_mc and reg_md DuckDB isolation and zero-day Champions damage calc fallback."""
        reg_mc = get_registry("reg_mc")
        reg_md = get_registry("reg_md")
        self.assertIsNot(reg_mc, reg_md)

        mc_standings = reg_mc.con.execute("SELECT COUNT(*) FROM tournament_standings").fetchone()[0]
        md_standings = reg_md.con.execute("SELECT COUNT(*) FROM tournament_standings").fetchone()[0]
        self.assertGreater(mc_standings, 0)
        self.assertEqual(md_standings, 0)

        with use_regulation("reg_md") as active_reg:
            self.assertEqual(active_reg.regulation, "reg_md")
            cmd_cnt = active_reg.con.execute(
                "SELECT COUNT(*) FROM conditions WHERE LOWER(name) = 'commanded'"
            ).fetchone()[0]
            self.assertGreaterEqual(cmd_cnt, 1)

        calc = get_champions_calc()
        res = calc.calculate_one(
            DamageCalcRequest(
                attacker=CalcPokemonSpec(
                    species="Heatran",
                    nature="Modest",
                    sp={"hp": 20, "spa": 32, "spe": 14},
                    overrides={
                        "baseStats": {"hp": 91, "atk": 90, "def": 106, "spa": 130, "spd": 106, "spe": 77},
                        "types": ["Fire", "Steel"],
                    },
                ),
                defender=CalcPokemonSpec(
                    species="Dondozo",
                    nature="Impish",
                    sp={"hp": 32, "def": 20, "spd": 14},
                    overrides={
                        "baseStats": {"hp": 150, "atk": 100, "def": 115, "spa": 65, "spd": 65, "spe": 35},
                        "types": ["Water"],
                    },
                ),
                move=CalcMoveSpec(name="Earth Power"),
                field=CalcFieldSpec(game_type="Doubles"),
            )
        )
        self.assertTrue(res.ok)
        self.assertEqual(len(res.rolls_16), 16)

    def test_04_water_compaction_weakness_policy_and_special_order(self) -> None:
        """Verify Water Compaction (+2 Def), Weakness Policy (+2 Atk/+2 SpA), and Special Order (+1 SpA on Mega)."""
        import torch
        from engine.vgc_tensor_core.compiler import CHOICE_MEGA_OPP_A_START
        from engine.vgc_tensor_core.schema_and_tables import ItemID

        dead = {
            "species": "Incineroar",
            "ability": "Blaze",
            "item": "None",
            "types": ["Fire", "Dark"],
            "hp_cur": 0,
            "hp_max": 180,
            "stats": {"atk": 120, "def": 100, "spa": 100, "spd": 100, "spe": 80},
            "moves": ["Protect"],
        }
        # Heatran-Mega (Fire/Steel) with Water Compaction + Weakness Policy hit by weak Water Pulse
        t1_a = {
            "species": "Heatran-Mega",
            "ability": "Water Compaction",
            "item": "Weakness Policy",
            "types": ["Fire", "Steel"],
            "hp_cur": 198,
            "hp_max": 198,
            "stats": {"atk": 140, "def": 126, "spa": 195, "spd": 161, "spe": 87},
            "moves": ["Protect", "Magma Storm"],
        }
        # Tatsugiri ready to Mega Evolve into Tatsugiri-Curly-Mega with Special Order
        t1_b = {
            "species": "Tatsugiri",
            "ability": "Storm Drain",
            "item": "Tatsugirinite",
            "types": ["Dragon", "Water"],
            "hp_cur": 144,
            "hp_max": 144,
            "stats": {"atk": 63, "def": 80, "spa": 140, "spd": 115, "spe": 102},
            "can_mega": True,
            "mega_stats": {"atk": 85, "def": 110, "spa": 155, "spd": 145, "spe": 112},
            "mega_ability": "Special Order",
            "mega_types": ["Dragon", "Water"],
            "moves": [
                {"name": "Dragon Pulse", "type": "Dragon", "category": "Special", "bp": 85, "acc": 100, "target": "normal"},
                {"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"},
            ],
        }
        # Weak attacker clicking Water Pulse into Heatran-Mega
        t2_a = {
            "species": "Politoed",
            "ability": "Damp",
            "item": "None",
            "types": ["Water"],
            "hp_cur": 220,
            "hp_max": 220,
            "stats": {"atk": 80, "def": 110, "spa": 70, "spd": 120, "spe": 90},
            "moves": [
                {"name": "Water Pulse", "type": "Water", "category": "Special", "bp": 60, "acc": 100, "target": "normal"},
                {"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"},
            ],
        }
        state = self.compiler.compile_battle_state([t1_a, t1_b, dead, dead, t2_a, dead, dead, dead], field_spec={})
        # t1_a Heatran uses Protect=1 -> no wait, click Magma Storm=1 so Water Pulse lands; t1_b Mega + Protect (12+1=13)
        t1_c = torch.tensor([[1, CHOICE_MEGA_OPP_A_START + 1]], dtype=torch.long)
        t2_c = torch.tensor([[0, 0]], dtype=torch.long)
        pre = execute_pre_attack_phases(
            state.field_tensor,
            state.roster_tensor,
            state.moves_tensor,
            t1_c,
            t2_c,
            tables=self.compiler.tables,
        )
        # Special Order granted Tatsugiri-Mega +1 SpA during Barrier 2 Mega Evolution
        self.assertEqual(float(pre.P[0, 0, SLOT_TRAINER_1_B, MonIdx.ABILITY_ID]), float(AbilityID.SPECIAL_ORDER))
        self.assertEqual(float(pre.P[0, 0, SLOT_TRAINER_1_B, MonIdx.BOOST_SPA]), 1.0)

        res = execute_attack_cascade(
            state.field_tensor,
            state.roster_tensor,
            state.moves_tensor,
            t1_c,
            t2_c,
            pre,
            self.compiler.tables,
            num_mc_samples=4,
            rng_seed=11,
        )
        # Water Compaction (+2 Def) and Weakness Policy (+2 Atk, +2 SpA, consumed) both triggered!
        self.assertEqual(float(res.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.BOOST_DEF].mean()), 2.0)
        self.assertEqual(float(res.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.BOOST_ATK].mean()), 2.0)
        self.assertEqual(float(res.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.BOOST_SPA].mean()), 2.0)
        self.assertEqual(float(res.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.ITEM_ACTIVE].mean()), 0.0)
        self.assertEqual(float(res.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.ITEM_ID].mean()), float(ItemID.WEAKNESS_POLICY))

    def test_05_costar_download_adrenaline_orb_and_storm_drain(self) -> None:
        """Verify Costar ally boost copy, Download +1 Atk/+1 SpA, Adrenaline Orb +1 Spe, and Storm Drain."""
        import torch

        dead = {
            "species": "Snorlax",
            "ability": "Thick Fat",
            "item": "None",
            "types": ["Normal"],
            "hp_cur": 0,
            "hp_max": 200,
            "stats": {"atk": 120, "def": 100, "spa": 80, "spd": 120, "spe": 50},
            "moves": ["Protect"],
        }
        # t1_a switches out to Flamigo (Costar), copying t1_b's +2 Atk/+1 Spe boosts!
        # Meanwhile t2_a Intimidates t1_b (who holds Adrenaline Orb -> +1 Spe, item consumed!)
        t1_a = {
            "species": "Snorlax",
            "ability": "Thick Fat",
            "item": "None",
            "types": ["Normal"],
            "hp_cur": 200,
            "hp_max": 200,
            "stats": {"atk": 120, "def": 100, "spa": 80, "spd": 120, "spe": 50},
            "moves": ["Protect"],
        }
        t1_b = {
            "species": "Baxcalibur",
            "ability": "Thermal Exchange",
            "item": "Adrenaline Orb",
            "types": ["Dragon", "Ice"],
            "hp_cur": 210,
            "hp_max": 210,
            "stats": {"atk": 180, "def": 120, "spa": 80, "spd": 100, "spe": 120},
            "boosts": {"atk": 2, "spe": 1},
            "moves": ["Protect"],
        }
        t1_bench1 = {
            "species": "Flamigo",
            "ability": "Costar",
            "item": "Focus Sash",
            "types": ["Flying", "Fighting"],
            "hp_cur": 157,
            "hp_max": 157,
            "stats": {"atk": 167, "def": 94, "spa": 95, "spd": 84, "spe": 142},
            "moves": ["Close Combat", "Brave Bird", "Protect"],
        }
        t2_a = {
            "species": "Snorlax",
            "ability": "Thick Fat",
            "item": "None",
            "types": ["Normal"],
            "hp_cur": 240,
            "hp_max": 240,
            "stats": {"atk": 120, "def": 80, "spa": 80, "spd": 150, "spe": 50},
            "moves": ["Protect"],
        }
        t2_b = {
            "species": "Porygon-Z",
            "ability": "Download",
            "item": "None",
            "types": ["Normal"],
            "hp_cur": 170,
            "hp_max": 170,
            "stats": {"atk": 90, "def": 90, "spa": 180, "spd": 95, "spe": 140},
            "moves": ["Tri Attack", "Protect"],
        }
        t2_bench1 = {
            "species": "Incineroar",
            "ability": "Intimidate",
            "item": "None",
            "types": ["Fire", "Dark"],
            "hp_cur": 202,
            "hp_max": 202,
            "stats": {"atk": 135, "def": 110, "spa": 90, "spd": 110, "spe": 160},
            "moves": ["Protect"],
        }
        state = self.compiler.compile_battle_state(
            [t1_a, t1_b, t1_bench1, dead, t2_a, t2_b, t2_bench1, dead],
            field_spec={},
        )
        F0, P0 = resolve_turn_zero_lead_entry(state.field_tensor, state.roster_tensor, tables=self.compiler.tables)
        # Porygon-Z Download vs t1_a(Def 100, SpD 120) + t1_b(Def 120, SpD 100) -> sum_def 220 == sum_spd 220 -> +1 SpA!
        self.assertEqual(float(P0[SLOT_TRAINER_2_B, MonIdx.BOOST_SPA]), 1.0)

        # Turn 1: t1_a switches to Flamigo (Costar); t2_a switches to Incineroar (Intimidate)
        t1_c = torch.tensor([[CHOICE_SWITCH_BENCH1, 0]], dtype=torch.long)
        t2_c = torch.tensor([[CHOICE_SWITCH_BENCH1, 1]], dtype=torch.long)
        pre = execute_pre_attack_phases(F0, P0, state.moves_tensor, t1_c, t2_c, tables=self.compiler.tables)
        # Incineroar (160 Spe) acts before Flamigo (142 Spe): Intimidates Baxcalibur (+2 -> +1 Atk, Adrenaline Orb -> +2 Spe),
        # then Flamigo (Costar) copies Baxcalibur's +1 Atk / +2 Spe (and takes Intimidate earlier? No, Flamigo switches in after faster? Wait: both voluntary switches enter in speed order!).
        self.assertEqual(float(pre.P[0, 0, SLOT_TRAINER_1_B, MonIdx.BOOST_SPE]), 2.0)
        self.assertEqual(float(pre.P[0, 0, SLOT_TRAINER_1_B, MonIdx.ITEM_ACTIVE]), 0.0)
        self.assertEqual(float(pre.P[0, 0, SLOT_TRAINER_1_A, MonIdx.BOOST_SPE]), 2.0)

        # Storm Drain Water redirection + immunity + +1 SpA
        sd_ally = {
            "species": "Tatsugiri",
            "ability": "Storm Drain",
            "item": "Focus Sash",
            "types": ["Dragon", "Water"],
            "hp_cur": 144,
            "hp_max": 144,
            "stats": {"atk": 63, "def": 80, "spa": 140, "spd": 115, "spe": 102},
            "moves": ["Dragon Pulse"],
        }
        foe_water = {
            "species": "Dondozo",
            "ability": "Unaware",
            "item": "None",
            "types": ["Water"],
            "hp_cur": 250,
            "hp_max": 250,
            "stats": {"atk": 150, "def": 120, "spa": 80, "spd": 90, "spe": 150},
            "moves": [{"name": "Liquidation", "type": "Water", "category": "Physical", "bp": 85, "acc": 100, "target": "normal"}],
        }
        st_sd = self.compiler.compile_battle_state([t1_a, sd_ally, dead, dead, foe_water, dead, dead, dead], field_spec={})
        t1_pass = torch.tensor([[0, 0]], dtype=torch.long)
        t2_hit_a = torch.tensor([[0, 0]], dtype=torch.long)  # Foe aims Water move at t1_a (Snorlax), Storm Drain ally pulls it!
        pre_sd = execute_pre_attack_phases(st_sd.field_tensor, st_sd.roster_tensor, st_sd.moves_tensor, t1_pass, t2_hit_a, tables=self.compiler.tables)
        res_sd = execute_attack_cascade(st_sd.field_tensor, st_sd.roster_tensor, st_sd.moves_tensor, t1_pass, t2_hit_a, pre_sd, self.compiler.tables, num_mc_samples=4)
        self.assertEqual(float(res_sd.P[0, 0, :, SLOT_TRAINER_1_A, MonIdx.HP_CUR].mean()), 200.0)
        self.assertEqual(float(res_sd.P[0, 0, :, SLOT_TRAINER_1_B, MonIdx.HP_CUR].mean()), 144.0)
        self.assertEqual(float(res_sd.P[0, 0, :, SLOT_TRAINER_1_B, MonIdx.BOOST_SPA].mean()), 1.0)

    def test_06_transistor_dragons_maw_toxic_boost_water_veil_and_slow_start(self) -> None:
        """Verify Transistor, Dragon's Maw, Champions 2x Toxic Boost, Water Veil + Orbs EoT, Slow Start, Dragon Energy, and Choice Specs."""
        import torch
        from engine.vgc_tensor_core.phases_pre_attack import compute_active_effective_speeds
        from engine.vgc_tensor_core.state_machine import VgcTensorStateMachine

        sm = VgcTensorStateMachine(backend="torch", device="cpu")
        dead = {
            "species": "Incineroar",
            "ability": "Blaze",
            "item": "None",
            "types": ["Fire", "Dark"],
            "hp_cur": 0,
            "hp_max": 200,
            "stats": {"atk": 120, "def": 100, "spa": 90, "spd": 100, "spe": 80},
            "moves": ["Protect"],
        }
        dummy_av = {
            "species": "Snorlax",
            "ability": "Thick Fat",
            "item": "Assault Vest",
            "types": ["Normal"],
            "hp_cur": 300,
            "hp_max": 300,
            "stats": {"atk": 110, "def": 110, "spa": 80, "spd": 120, "spe": 50},
            "moves": [{"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"}],
        }
        dummy = {
            **dummy_av,
            "item": "None",
            "moves": [{"name": "Facade", "type": "Normal", "category": "Physical", "bp": 70, "acc": 100, "target": "normal"}],
        }
        # Assault Vest blocks Status Protect in LogicalConstraintEngine
        st_av = self.compiler.compile_battle_state([dummy_av, dead, dead, dead, dead, dead, dead, dead], field_spec={})
        valid_av, _, _, _ = self.logic._compute_slot_26_constraints_numpy(
            st_av.field_tensor.cpu().numpy(),
            st_av.roster_tensor.cpu().numpy(),
            st_av.moves_tensor.cpu().numpy(),
            SLOT_TRAINER_1_A, SLOT_TRAINER_1_B, SLOT_TRAINER_2_A, SLOT_TRAINER_2_B, SLOT_TRAINER_1_BENCH1, SLOT_TRAINER_1_BENCH2, 0.0,
        )
        self.assertEqual(float(valid_av[0]), 0.0)

        # Regieleki (Transistor + Choice Specs) vs neutral dummy
        def _step_board(board, k: int = 16, seed: int = 7):
            return sm.step(
                F=board.field_tensor,
                P=board.roster_tensor,
                M_moves=board.moves_tensor,
                trainer_1_choices=torch.tensor([[0, 0]], dtype=torch.long),
                trainer_2_choices=torch.tensor([[0, 0]], dtype=torch.long),
                num_mc_samples=k,
                rng_seed=seed,
            )

        eleki_on = {
            "species": "Regieleki", "ability": "Transistor", "item": "Choice Specs",
            "types": ["Electric"], "hp_cur": 160, "hp_max": 160,
            "stats": {"atk": 100, "def": 70, "spa": 152, "spd": 70, "spe": 220},
            "moves": [{"name": "Thunderbolt", "type": "Electric", "category": "Special", "bp": 90, "acc": 100, "target": "normal"}],
        }
        eleki_off = {**eleki_on, "ability": "None", "item": "None"}
        r_on = _step_board(self.compiler.compile_battle_state([eleki_on, dead, dead, dead, dummy, dead, dead, dead]), k=16, seed=7)
        r_off = _step_board(self.compiler.compile_battle_state([eleki_off, dead, dead, dead, dummy, dead, dead, dead]), k=16, seed=7)
        self.assertGreater(float(r_on.attack_cascade.mean_damage_dealt[0, 0, 0]), 1.80 * float(r_off.attack_cascade.mean_damage_dealt[0, 0, 0]))
        self.assertEqual(float(r_on.P[0, 0, 0, SLOT_TRAINER_1_A, MonIdx.CHOICE_LOCKED_MOVE]), 0.0)

        # Zangoose Champions 2.0x Toxic Boost vs poisoned None; plus Flame Orb / Toxic Orb EoT activation + Water Veil burn immunity
        zang_psn = {
            "species": "Zangoose", "ability": "Toxic Boost", "item": "Toxic Orb",
            "types": ["Normal"], "hp_cur": 180, "hp_max": 180, "status": "psn",
            "stats": {"atk": 160, "def": 80, "spa": 80, "spd": 80, "spe": 130},
            "moves": [{"name": "Facade", "type": "Normal", "category": "Physical", "bp": 70, "acc": 100, "target": "normal"}],
        }
        zang_psn_plain = {**zang_psn, "ability": "None"}
        zang_clean = {**zang_psn, "ability": "None", "status": "healthy"}
        r_tb_1 = _step_board(self.compiler.compile_battle_state([zang_psn, dead, dead, dead, dummy, dead, dead, dead]), k=16, seed=9)
        r_tb_plain = _step_board(self.compiler.compile_battle_state([zang_psn_plain, dead, dead, dead, dummy, dead, dead, dead]), k=16, seed=9)
        r_tb_0 = _step_board(self.compiler.compile_battle_state([zang_clean, dead, dead, dead, dummy, dead, dead, dead]), k=16, seed=9)
        # Champions Toxic Boost gives exact 2.0x Physical Power
        self.assertGreater(float(r_tb_1.attack_cascade.mean_damage_dealt[0, 0, 0]), 1.90 * float(r_tb_plain.attack_cascade.mean_damage_dealt[0, 0, 0]))
        # Healthy Toxic Orb holder became Badly Poisoned (Toxic) at EoT
        self.assertEqual(float(r_tb_0.P[0, 0, 0, SLOT_TRAINER_1_A, MonIdx.STATUS_TOXIC]), 1.0)

        # Slow Start halves Spe; Water Veil + Flame Orb stays healthy
        regi_wv = [
            {
                "species": "Regigigas", "ability": "Slow Start", "item": "Flame Orb",
                "types": ["Normal"], "hp_cur": 200, "hp_max": 200,
                "stats": {"atk": 180, "def": 130, "spa": 100, "spd": 130, "spe": 120},
                "moves": ["Protect"],
            },
            {
                "species": "Dondozo", "ability": "Water Veil", "item": "Flame Orb",
                "types": ["Water"], "hp_cur": 240, "hp_max": 240,
                "stats": {"atk": 120, "def": 130, "spa": 80, "spd": 90, "spe": 55},
                "moves": ["Protect"],
            },
            dead, dead, dummy, dead, dead, dead,
        ]
        st_ss = self.compiler.compile_battle_state(regi_wv)
        eff_spes = compute_active_effective_speeds(st_ss.field_tensor, st_ss.roster_tensor)
        self.assertEqual(float(eff_spes[0]), 60.0)
        r_ss = _step_board(st_ss, k=4, seed=5)
        self.assertEqual(float(r_ss.P[0, 0, 0, SLOT_TRAINER_1_A, MonIdx.STATUS_BURN]), 1.0)
        self.assertEqual(float(r_ss.P[0, 0, 0, SLOT_TRAINER_1_B, MonIdx.STATUS_HEALTHY]), 1.0)

        # Regidrago Dragon's Maw + Dragon Energy full HP vs half HP
        drago_full = {
            "species": "Regidrago", "ability": "Dragon's Maw", "item": "None",
            "types": ["Dragon"], "hp_cur": 260, "hp_max": 260,
            "stats": {"atk": 120, "def": 70, "spa": 152, "spd": 70, "spe": 100},
            "moves": [{"name": "Dragon Energy", "type": "Dragon", "category": "Special", "bp": 150, "acc": 100, "target": "allAdjacentFoes"}],
        }
        drago_half = {**drago_full, "hp_cur": 130}
        with use_regulation("reg_md"):
            comp_md = ShowdownTensorCompiler(backend="torch", device="cpu")
            r_df = _step_board(comp_md.compile_battle_state([drago_full, dead, dead, dead, dummy, dead, dead, dead]), k=8, seed=3)
            r_dh = _step_board(comp_md.compile_battle_state([drago_half, dead, dead, dead, dummy, dead, dead, dead]), k=8, seed=3)
        self.assertGreater(float(r_df.attack_cascade.mean_damage_dealt[0, 0, 0]), 1.8 * float(r_dh.attack_cascade.mean_damage_dealt[0, 0, 0]))

    def test_07_hardened_bridge_fallback_parity_for_reg_md(self) -> None:
        """Verify bridge.py Python Champions fallback handles Reg M-D items, abilities, and move overrides accurately."""
        from engine.damage_calc.bridge import _fallback_champions_damage

        with use_regulation("reg_md"):
            r_band = _fallback_champions_damage(
                DamageCalcRequest(
                    attacker=CalcPokemonSpec(species="Regidrago", ability="Dragon's Maw", item="Choice Band", nature="Adamant", sp={"atk": 32, "hp": 32}),
                    defender=CalcPokemonSpec(species="Dondozo", ability="Unaware", nature="Impish", sp={"hp": 32, "def": 32}),
                    move=CalcMoveSpec(name="Order Up"),
                )
            )
            r_plain = _fallback_champions_damage(
                DamageCalcRequest(
                    attacker=CalcPokemonSpec(species="Regidrago", ability="None", item="None", nature="Adamant", sp={"atk": 32, "hp": 32}),
                    defender=CalcPokemonSpec(species="Dondozo", ability="Unaware", nature="Impish", sp={"hp": 32, "def": 32}),
                    move=CalcMoveSpec(name="Order Up"),
                )
            )
            r_av = _fallback_champions_damage(
                DamageCalcRequest(
                    attacker=CalcPokemonSpec(species="Regieleki", ability="Transistor", item="Choice Specs", nature="Timid", sp={"spa": 32, "spe": 32}),
                    defender=CalcPokemonSpec(species="Dondozo", ability="Unaware", item="Assault Vest", nature="Careful", sp={"hp": 32, "spd": 32}),
                    move=CalcMoveSpec(name="Thunder Cage"),
                )
            )
            r_fd = _fallback_champions_damage(
                DamageCalcRequest(
                    attacker=CalcPokemonSpec(species="Cryogonal", ability="Levitate", nature="Modest", sp={"spa": 32, "spe": 32}),
                    defender=CalcPokemonSpec(species="Dondozo", ability="Water Veil", nature="Careful", sp={"hp": 32, "spd": 32}),
                    move=CalcMoveSpec(name="Freeze-Dry"),
                )
            )
            assert r_band is not None and r_plain is not None and r_av is not None and r_fd is not None
            self.assertEqual(len(r_band.rolls_16), 16)
            self.assertGreater(r_band.max_damage, 2 * r_plain.max_damage)
            self.assertGreater(r_av.max_damage, 0)
            self.assertGreater(r_fd.min_damage, 100)

    def test_08_studio_live_regulation_switch_and_lead_lab_reg_md(self) -> None:
        """Verify live Studio switch from reg_mc -> reg_md validates, solves Lead Lab, Deep Turn-1, and Prep Tools without leaking reg_mc."""
        from pathlib import Path
        import tempfile
        from apps.replay_coach.server import ReplayCoachAppState
        from engine.solver.lead_matchup_solver import LeadMatchupConfig

        reg_md_paste_1 = """
Heatran @ Heatranite
Ability: Flash Fire
Level: 50
Modest Nature
EVs: 252 HP / 252 SpA / 12 SpD
- Heat Wave
- Earth Power
- Flash Cannon
- Protect

Tatsugiri @ Tatsugirinite
Ability: Commander
Level: 50
Timid Nature
EVs: 12 HP / 252 SpA / 252 Spe
- Muddy Water
- Dragon Pulse
- Icy Wind
- Protect

Dondozo @ Assault Vest
Ability: Unaware
Level: 50
Impish Nature
EVs: 252 HP / 12 Atk / 252 Def
- Wave Crash
- Order Up
- Heavy Slam
- Earthquake

Regieleki @ Choice Specs
Ability: Transistor
Level: 50
Timid Nature
EVs: 12 HP / 252 SpA / 252 Spe
- Thunder Cage
- Electroweb
- Volt Switch
- Hyper Beam

Latias @ Latiasite
Ability: Levitate
Level: 50
Timid Nature
EVs: 252 HP / 12 SpA / 252 Spe
- Mist Ball
- Dragon Pulse
- Tailwind
- Protect

Flamigo @ Focus Sash
Ability: Costar
Level: 50
Jolly Nature
EVs: 12 HP / 252 Atk / 252 Spe
- Close Combat
- Brave Bird
- Wide Guard
- Protect
""".strip()

        reg_md_paste_2 = """
Latios @ Latiosite
Ability: Levitate
Level: 50
Timid Nature
EVs: 12 HP / 252 SpA / 252 Spe
- Luster Purge
- Dragon Pulse
- Tailwind
- Protect

Regidrago @ Choice Band
Ability: Dragon's Maw
Level: 50
Adamant Nature
EVs: 252 HP / 252 Atk / 12 Spe
- Outrage
- Dragon Claw
- Earthquake
- Crunch

Cryogonal @ Weakness Policy
Ability: Levitate
Level: 50
Modest Nature
EVs: 252 HP / 252 SpA / 12 Spe
- Freeze-Dry
- Ice Beam
- Flash Cannon
- Protect

Porygon-Z @ Choice Specs
Ability: Download
Level: 50
Modest Nature
EVs: 12 HP / 252 SpA / 252 Spe
- Tri Attack
- Shadow Ball
- Ice Beam
- Thunderbolt

Cobalion @ Leftovers
Ability: Justified
Level: 50
Jolly Nature
EVs: 252 HP / 12 Atk / 252 Spe
- Sacred Sword
- Iron Head
- Quick Guard
- Protect

Tyranitar @ Tyranitarite
Ability: Sand Stream
Level: 50
Adamant Nature
EVs: 252 HP / 252 Atk / 12 SpD
- Rock Slide
- Knock Off
- High Horsepower
- Protect
""".strip()

        # Verify reg_mc does NOT contain Regieleki prior to or after the Studio reg_md test
        self.assertIsNone(get_registry("reg_mc").get_pokemon("Regieleki"))

        with tempfile.TemporaryDirectory() as tmp_dir:
            with use_regulation("reg_mc"):
                app_state = ReplayCoachAppState(
                    preload_sample=False,
                    db_path=Path(tmp_dir) / "studio_md_e2e.duckdb",
                    device="cpu",
                )
            try:
                app_state.update_user_profile(active_regulation="reg_md")
                self.assertEqual(app_state.active_regulation, "reg_md")

                with use_regulation(app_state.active_regulation):
                    val_1 = app_state.ots_db.validate_paste(reg_md_paste_1)
                    self.assertTrue(val_1["valid"], msg=f"T1 validation failed: {val_1}")
                    self.assertEqual(val_1["mode"], "complete_66sp")
                    val_2 = app_state.ots_db.validate_paste(reg_md_paste_2)
                    self.assertTrue(val_2["valid"], msg=f"T2 validation failed: {val_2}")
                    self.assertEqual(val_2["mode"], "complete_66sp")
                    app_state.ots_db.save_roster(
                        roster_id="md_e2e_t1",
                        display_name="Reg M-D Team 1",
                        trainer_hint="trainer_1",
                        paste_text=reg_md_paste_1,
                        team_scope="own",
                        regulation="Reg M-D",
                    )
                    app_state.ots_db.save_roster(
                        roster_id="md_e2e_t2",
                        display_name="Reg M-D Team 2",
                        trainer_hint="trainer_2",
                        paste_text=reg_md_paste_2,
                        team_scope="rival",
                        regulation="Reg M-D",
                    )

                job_summary = app_state.create_lead_lab_job(
                    t1_roster_id="md_e2e_t1",
                    t2_roster_id="md_e2e_t2",
                    preset="fast",
                    compute_mode="cpu",
                )
                self.assertEqual(job_summary["num_t1_modes"], 90)
                self.assertEqual(job_summary["num_t2_modes"], 90)
                self.assertIn("Regieleki", job_summary["t1_species"])

                # Verify deep Turn-1 simulation inside Reg M-D context & dynamic LeadMatchupSolver
                deep = app_state.run_lead_lab_deep_turn1(
                    job_id=job_summary["job_id"],
                    mode_1_idx=0,
                    mode_2_idx=0,
                    num_mc=8,
                )
                self.assertIn("mode_1", deep)
                self.assertIn("mode_2", deep)

                # Exercise LeadMatchupSolver dynamic use_regulation("reg_md") path with compact 4-mon teams
                compact_1 = "\n\n".join(reg_md_paste_1.split("\n\n")[:4])
                compact_2 = "\n\n".join(reg_md_paste_2.split("\n\n")[:4])
                solver = app_state._get_lead_solver()
                with use_regulation("reg_md"):
                    lead_res = solver.solve_90x90_matchup(
                        trainer_1_paste=compact_1,
                        trainer_2_paste=compact_2,
                        config=LeadMatchupConfig(num_rng_samples=4, compute_mode="cpu"),
                    )
                self.assertGreater(len(lead_res.trainer_1_top_brings), 0)
                self.assertGreater(len(lead_res.trainer_1_nash_weights), 0)
                self.assertIn("Regieleki", lead_res.trainer_1_species)
                with use_regulation("reg_md"):
                    self.assertEqual(solver.repo.registry.regulation, "reg_md")

                # Verify offline Prep Tool works under reg_md too
                prep = app_state.generate_prep_tool(
                    kind="speed_tiers",
                    roster_id="md_e2e_t1",
                    lang="en",
                )
                self.assertTrue(prep["ok"])
            finally:
                app_state.close()

        self.assertIsNone(get_registry("reg_mc").get_pokemon("Regieleki"))

    def test_09_reg_md_abilities_resist_berry_and_mirror_herb(self) -> None:
        """Verify Shuca Berry, Supreme Overlord, Weak Armor, Heatproof, Reckless, Magic Guard, Cud Chew & Mirror Herb."""
        import torch
        from engine.vgc_tensor_core.schema_and_tables import ItemID
        from engine.vgc_tensor_core.state_machine import _execute_end_of_turn_torch

        mv_prot = {"name": "Protect", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "priority": 4, "target": "self"}
        mv_eq = {"name": "Earthquake", "type": "Ground", "category": "Physical", "bp": 100, "acc": 100, "target": "allAdjacent"}
        mv_rs = {"name": "Rock Slide", "type": "Rock", "category": "Physical", "bp": 75, "acc": 100, "target": "allAdjacentFoes"}
        mv_ft = {"name": "Flamethrower", "type": "Fire", "category": "Special", "bp": 90, "acc": 100, "target": "normal"}
        mv_sd = {"name": "Swords Dance", "type": "Normal", "category": "Status", "bp": 0, "acc": 100, "target": "self", "boosts": {"atk": 2}}
        mv_kc = {"name": "Kowtow Cleave", "type": "Dark", "category": "Physical", "bp": 85, "acc": 100, "target": "normal"}
        mv_bb = {"name": "Brave Bird", "type": "Flying", "category": "Physical", "bp": 120, "acc": 100, "target": "normal", "recoil_pct": 0.33}
        mv_psy = {"name": "Psychic", "type": "Psychic", "category": "Special", "bp": 90, "acc": 100, "target": "normal"}

        def _slot(species: str, abil: str, item: str, types: list[str], moves: list[dict], spe: int = 100, hp: int = 200) -> dict:
            return {
                "species": species,
                "ability": abil,
                "item": item,
                "types": types,
                "hp_cur": hp,
                "hp_max": hp,
                "stats": {"atk": 150, "def": 120, "spa": 150, "spd": 120, "spe": spe},
                "moves": moves,
            }

        # 1. Shuca Berry + Weak Armor + Magic Guard Life Orb
        roster = [
            _slot("Garchomp", "Rough Skin", "Life Orb", ["Dragon", "Ground"], [mv_eq, mv_rs, mv_prot, mv_kc], spe=160),
            _slot("Clefable", "Magic Guard", "Life Orb", ["Fairy"], [mv_ft, mv_prot, mv_psy, mv_prot], spe=90),
            _slot("Kingambit", "Supreme Overlord", "Sitrus Berry", ["Dark", "Steel"], [mv_sd, mv_kc, mv_prot, mv_prot], spe=80),
            _slot("Staraptor", "Reckless", "Choice Scarf", ["Normal", "Flying"], [mv_bb, mv_prot, mv_prot, mv_prot], spe=150),
            _slot("Heatran", "Flash Fire", "Shuca Berry", ["Fire", "Steel"], [mv_prot, mv_ft, mv_psy, mv_prot], spe=100, hp=220),
            _slot("Armarouge", "Weak Armor", "Mirror Herb", ["Fire", "Psychic"], [mv_prot, mv_psy, mv_ft, mv_prot], spe=85, hp=220),
            _slot("Sinistcha", "Heatproof", "Sitrus Berry", ["Grass", "Ghost"], [mv_prot, mv_psy, mv_prot, mv_prot], spe=70),
            _slot("Farigiraf", "Cud Chew", "Sitrus Berry", ["Normal", "Psychic"], [mv_prot, mv_psy, mv_prot, mv_prot], spe=60),
        ]
        st = self.compiler.compile_battle_state(roster, field_spec={})
        self.assertEqual(float(st.roster_tensor[SLOT_TRAINER_1_B, MonIdx.ABILITY_ID]), float(AbilityID.MAGIC_GUARD))
        self.assertEqual(float(st.roster_tensor[SLOT_TRAINER_2_A, MonIdx.ITEM_ID]), float(ItemID.SHUCA_BERRY))
        self.assertEqual(float(st.roster_tensor[SLOT_TRAINER_2_B, MonIdx.ABILITY_ID]), float(AbilityID.WEAK_ARMOR))
        self.assertEqual(float(st.roster_tensor[SLOT_TRAINER_2_B, MonIdx.ITEM_ID]), float(ItemID.MIRROR_HERB))

        # Weak Armor (-1 Def / +2 Spe on Rock Slide) + Magic Guard (0 Life Orb recoil on Flamethrower -> Armarouge)
        t1_c = torch.tensor([[1, 4]], dtype=torch.long)  # Garchomp Rock Slide, Clefable Flamethrower -> Armarouge
        t2_c = torch.tensor([[0, 1]], dtype=torch.long)  # Heatran Protect, Armarouge Psychic -> Garchomp
        pre = execute_pre_attack_phases(st.field_tensor, st.roster_tensor, st.moves_tensor, t1_c, t2_c, tables=self.compiler.tables)
        res = execute_attack_cascade(st.field_tensor, st.roster_tensor, st.moves_tensor, t1_c, t2_c, pre, self.compiler.tables, num_mc_samples=1, rng_seed=7)
        self.assertEqual(float(res.P[0, 0, 0, SLOT_TRAINER_2_B, MonIdx.BOOST_DEF]), -1.0)
        self.assertEqual(float(res.P[0, 0, 0, SLOT_TRAINER_2_B, MonIdx.BOOST_SPE]), 2.0)
        self.assertEqual(float(res.P[0, 0, 0, SLOT_TRAINER_1_B, MonIdx.HP_CUR]), float(st.roster_tensor[SLOT_TRAINER_1_B, MonIdx.HP_CUR]))

        # Shuca Berry halves 4x Earthquake on Heatran and consumes berry
        st_shuca = self.compiler.compile_battle_state(roster, field_spec={})
        st_plain = self.compiler.compile_battle_state(roster, field_spec={})
        st_plain.roster_tensor[SLOT_TRAINER_2_A, MonIdx.ITEM_ID] = float(ItemID.NONE)
        st_plain.roster_tensor[SLOT_TRAINER_2_A, MonIdx.ITEM_ACTIVE] = 0.0
        eq_t1 = torch.tensor([[0, 1]], dtype=torch.long)  # Garchomp EQ, Clefable Protect
        eq_t2 = torch.tensor([[2, 0]], dtype=torch.long)  # Heatran Psychic, Armarouge Protect
        pre_s = execute_pre_attack_phases(st_shuca.field_tensor, st_shuca.roster_tensor, st_shuca.moves_tensor, eq_t1, eq_t2, tables=self.compiler.tables)
        res_s = execute_attack_cascade(st_shuca.field_tensor, st_shuca.roster_tensor, st_shuca.moves_tensor, eq_t1, eq_t2, pre_s, self.compiler.tables, num_mc_samples=1, rng_seed=11)
        pre_p = execute_pre_attack_phases(st_plain.field_tensor, st_plain.roster_tensor, st_plain.moves_tensor, eq_t1, eq_t2, tables=self.compiler.tables)
        res_p = execute_attack_cascade(st_plain.field_tensor, st_plain.roster_tensor, st_plain.moves_tensor, eq_t1, eq_t2, pre_p, self.compiler.tables, num_mc_samples=1, rng_seed=11)
        self.assertGreater(float(res_s.P[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.HP_CUR]), float(res_p.P[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.HP_CUR]))
        self.assertEqual(float(res_s.P[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.ITEM_ACTIVE]), 0.0)

        # 2. Mirror Herb copies Swords Dance (+2 Atk) + Supreme Overlord (+20% w/ 2 fainted allies) + Reckless (1.2x Brave Bird) + Heatproof (0.5x Fire)
        roster_2 = [
            _slot("Kingambit", "Supreme Overlord", "Sitrus Berry", ["Dark", "Steel"], [mv_sd, mv_kc, mv_prot, mv_prot], spe=120),
            _slot("Staraptor", "Reckless", "Sitrus Berry", ["Normal", "Flying"], [mv_bb, mv_ft, mv_prot, mv_prot], spe=150),
            _slot("Clefable", "Magic Guard", "Life Orb", ["Fairy"], [mv_ft, mv_prot, mv_psy, mv_prot], spe=90),
            _slot("Garchomp", "Rough Skin", "Life Orb", ["Dragon", "Ground"], [mv_eq, mv_prot, mv_rs, mv_prot], spe=160),
            _slot("Armarouge", "Weak Armor", "Mirror Herb", ["Fire", "Psychic"], [mv_prot, mv_psy, mv_ft, mv_prot], spe=85, hp=260),
            _slot("Sinistcha", "Heatproof", "Sitrus Berry", ["Grass", "Ghost"], [mv_prot, mv_psy, mv_prot, mv_prot], spe=70, hp=260),
            _slot("Farigiraf", "Cud Chew", "Sitrus Berry", ["Normal", "Psychic"], [mv_prot, mv_psy, mv_prot, mv_prot], spe=60),
            _slot("Heatran", "Flash Fire", "Shuca Berry", ["Fire", "Steel"], [mv_prot, mv_ft, mv_psy, mv_prot], spe=100),
        ]
        st_mh = self.compiler.compile_battle_state(roster_2, field_spec={})
        c_sd = torch.tensor([[0, 2]], dtype=torch.long)  # Kingambit Swords Dance, Staraptor Protect
        c_pr = torch.tensor([[0, 0]], dtype=torch.long)
        pre_mh = execute_pre_attack_phases(st_mh.field_tensor, st_mh.roster_tensor, st_mh.moves_tensor, c_sd, c_pr, tables=self.compiler.tables)
        res_mh = execute_attack_cascade(st_mh.field_tensor, st_mh.roster_tensor, st_mh.moves_tensor, c_sd, c_pr, pre_mh, self.compiler.tables, num_mc_samples=1, rng_seed=5)
        self.assertEqual(float(res_mh.P[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.BOOST_ATK]), 2.0)
        self.assertEqual(float(res_mh.P[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.ITEM_ACTIVE]), 0.0)

        # Supreme Overlord with 2 fainted allies boosts Kowtow Cleave damage
        st_so0 = self.compiler.compile_battle_state(roster_2, field_spec={})
        st_so2 = self.compiler.compile_battle_state(roster_2, field_spec={})
        st_so2.roster_tensor[2, MonIdx.HP_CUR] = 0.0
        st_so2.roster_tensor[2, MonIdx.ALIVE_FLAG] = 0.0
        st_so2.roster_tensor[3, MonIdx.HP_CUR] = 0.0
        st_so2.roster_tensor[3, MonIdx.ALIVE_FLAG] = 0.0
        c_kc = torch.tensor([[5, 2]], dtype=torch.long)  # Kingambit Kowtow Cleave -> Sinistcha, Staraptor Protect
        c_idle = torch.tensor([[0, 1]], dtype=torch.long)  # Armarouge Protect, Sinistcha Psychic
        pre_so0 = execute_pre_attack_phases(st_so0.field_tensor, st_so0.roster_tensor, st_so0.moves_tensor, c_kc, c_idle, tables=self.compiler.tables)
        r0 = execute_attack_cascade(st_so0.field_tensor, st_so0.roster_tensor, st_so0.moves_tensor, c_kc, c_idle, pre_so0, self.compiler.tables, num_mc_samples=1, rng_seed=3)
        pre_so2 = execute_pre_attack_phases(st_so2.field_tensor, st_so2.roster_tensor, st_so2.moves_tensor, c_kc, c_idle, tables=self.compiler.tables)
        r2 = execute_attack_cascade(st_so2.field_tensor, st_so2.roster_tensor, st_so2.moves_tensor, c_kc, c_idle, pre_so2, self.compiler.tables, num_mc_samples=1, rng_seed=3)
        self.assertGreater(float(r2.mean_damage_dealt[0, 0, 0]), float(r0.mean_damage_dealt[0, 0, 0]))

        # Reckless boosts Brave Bird by 1.2x; Heatproof halves Flamethrower on Sinistcha
        st_rec = self.compiler.compile_battle_state(roster_2, field_spec={})
        st_norec = self.compiler.compile_battle_state(roster_2, field_spec={})
        st_norec.roster_tensor[SLOT_TRAINER_1_B, MonIdx.ABILITY_ID] = float(AbilityID.NONE)
        c_bb = torch.tensor([[2, 0]], dtype=torch.long)  # Kingambit Protect, Staraptor Brave Bird -> Armarouge
        c_t2 = torch.tensor([[1, 0]], dtype=torch.long)  # Armarouge Psychic, Sinistcha Protect
        pr_r = execute_pre_attack_phases(st_rec.field_tensor, st_rec.roster_tensor, st_rec.moves_tensor, c_bb, c_t2, tables=self.compiler.tables)
        rr_r = execute_attack_cascade(st_rec.field_tensor, st_rec.roster_tensor, st_rec.moves_tensor, c_bb, c_t2, pr_r, self.compiler.tables, num_mc_samples=1, rng_seed=9)
        pr_n = execute_pre_attack_phases(st_norec.field_tensor, st_norec.roster_tensor, st_norec.moves_tensor, c_bb, c_t2, tables=self.compiler.tables)
        rr_n = execute_attack_cascade(st_norec.field_tensor, st_norec.roster_tensor, st_norec.moves_tensor, c_bb, c_t2, pr_n, self.compiler.tables, num_mc_samples=1, rng_seed=9)
        self.assertGreater(float(rr_r.mean_damage_dealt[0, 0, 1]), float(rr_n.mean_damage_dealt[0, 0, 1]))

        st_hp_on = self.compiler.compile_battle_state(roster_2, field_spec={})
        st_hp_off = self.compiler.compile_battle_state(roster_2, field_spec={})
        st_hp_off.roster_tensor[SLOT_TRAINER_2_B, MonIdx.ABILITY_ID] = float(AbilityID.NONE)
        c_ft = torch.tensor([[2, 5]], dtype=torch.long)  # Kingambit Protect, Staraptor Flamethrower -> Sinistcha
        c_t2_b = torch.tensor([[0, 1]], dtype=torch.long)
        p_hon = execute_pre_attack_phases(st_hp_on.field_tensor, st_hp_on.roster_tensor, st_hp_on.moves_tensor, c_ft, c_t2_b, tables=self.compiler.tables)
        r_hon = execute_attack_cascade(st_hp_on.field_tensor, st_hp_on.roster_tensor, st_hp_on.moves_tensor, c_ft, c_t2_b, p_hon, self.compiler.tables, num_mc_samples=1, rng_seed=13)
        p_hoff = execute_pre_attack_phases(st_hp_off.field_tensor, st_hp_off.roster_tensor, st_hp_off.moves_tensor, c_ft, c_t2_b, tables=self.compiler.tables)
        r_hoff = execute_attack_cascade(st_hp_off.field_tensor, st_hp_off.roster_tensor, st_hp_off.moves_tensor, c_ft, c_t2_b, p_hoff, self.compiler.tables, num_mc_samples=1, rng_seed=13)
        self.assertLess(float(r_hon.mean_damage_dealt[0, 0, 1]), float(r_hoff.mean_damage_dealt[0, 0, 1]) * 0.6)

        # 3. EoT: Magic Guard (0 burn chip), Heatproof (1/32 burn chip), Cud Chew (re-heals 25% Sitrus)
        roster_eot = [
            _slot("Clefable", "Magic Guard", "None", ["Fairy"], [mv_prot, mv_ft, mv_psy, mv_prot], hp=200),
            _slot("Farigiraf", "Cud Chew", "Sitrus Berry", ["Normal", "Psychic"], [mv_prot, mv_psy, mv_prot, mv_prot], hp=200),
            _slot("Garchomp", "Rough Skin", "Life Orb", ["Dragon", "Ground"], [mv_prot, mv_eq, mv_rs, mv_prot]),
            _slot("Kingambit", "Defiant", "Assault Vest", ["Dark", "Steel"], [mv_kc, mv_prot, mv_prot, mv_prot]),
            _slot("Sinistcha", "Heatproof", "Rocky Helmet", ["Grass", "Ghost"], [mv_prot, mv_psy, mv_prot, mv_prot], hp=192),
            _slot("Heatran", "Flash Fire", "Shuca Berry", ["Fire", "Steel"], [mv_prot, mv_ft, mv_psy, mv_prot]),
            _slot("Armarouge", "Weak Armor", "Weakness Policy", ["Fire", "Psychic"], [mv_prot, mv_psy, mv_ft, mv_prot]),
            _slot("Staraptor", "Reckless", "Choice Scarf", ["Normal", "Flying"], [mv_bb, mv_prot, mv_prot, mv_prot]),
        ]
        st_eot = self.compiler.compile_battle_state(roster_eot, field_spec={})
        F_e = st_eot.field_tensor.unsqueeze(0).unsqueeze(0).unsqueeze(0).clone()
        P_e = st_eot.roster_tensor.unsqueeze(0).unsqueeze(0).unsqueeze(0).clone()
        M_e = st_eot.moves_tensor.unsqueeze(0).unsqueeze(0).unsqueeze(0).clone()
        P_e[0, 0, 0, SLOT_TRAINER_1_A, MonIdx.STATUS_HEALTHY] = 0.0
        P_e[0, 0, 0, SLOT_TRAINER_1_A, MonIdx.STATUS_BURN] = 1.0
        P_e[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.STATUS_HEALTHY] = 0.0
        P_e[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.STATUS_BURN] = 1.0
        P_e[0, 0, 0, SLOT_TRAINER_1_B, MonIdx.HP_CUR] = 80.0
        cc_buf = torch.zeros((1, 1, 1, 8), dtype=torch.float32)
        cc_buf[0, 0, 0, SLOT_TRAINER_1_B] = 1.0
        eot_res = _execute_end_of_turn_torch(
            F_e, P_e, M_e, self.compiler.tables, extra_volatiles={"cud_chew_pending": cc_buf}
        )
        self.assertEqual(float(eot_res.P[0, 0, 0, SLOT_TRAINER_1_A, MonIdx.HP_CUR]), 200.0)
        self.assertEqual(float(eot_res.P[0, 0, 0, SLOT_TRAINER_2_A, MonIdx.HP_CUR]), 192.0 - 6.0)
        self.assertEqual(float(eot_res.P[0, 0, 0, SLOT_TRAINER_1_B, MonIdx.HP_CUR]), 80.0 + 50.0)


if __name__ == "__main__":
    unittest.main()
