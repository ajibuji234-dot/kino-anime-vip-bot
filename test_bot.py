import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from urllib.parse import urlencode

from aiohttp.test_utils import make_mocked_request

from config import Config
from database import Database
from services import check_mandatory_subscriptions, is_vip_or_privileged
from webapp_server import WebAppHandler, verify_telegram_init_data


class DummyBot:
    async def get_chat_member(self, chat_id, user_id):
        raise RuntimeError("Not subscribed")


class BotCoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.db = Database(self.db_path)
        await self.db.init()
        self.config = Config(
            bot_token="test",
            owner_id=999,
            db_path=self.db_path,
            web_port=8080,
        )

    async def asyncTearDown(self) -> None:
        self.tmpdir.cleanup()

    async def test_media_and_episodes_separation_and_18plus_gate(self) -> None:
        m1 = await self.db.create_media("101", "movie", "Inception", "Sci-fi", "", "", "", 999)
        await self.db.add_episode(m1, "vid_m1", "Full Movie", 7200)

        a1 = await self.db.create_media("A01", "anime", "Naruto", "Shonen", "", "", "", 999)
        await self.db.add_episode(a1, "vid_a1_1")
        await self.db.add_episode(a1, "vid_a1_2")
        await self.db.add_episode(a1, "vid_a1_3")

        v1 = await self.db.create_media("V18", "vip18_anime", "Secret Anime", "", "", "", "", 999)
        await self.db.add_episode(v1, "vid_v1_1")

        movies, m_total = await self.db.list_media_by_category("movie")
        animes, a_total = await self.db.list_media_by_category("anime")
        vips18, v_total = await self.db.list_media_by_category("vip18_anime")

        self.assertEqual(m_total, 1)
        self.assertEqual(a_total, 1)
        self.assertEqual(v_total, 1)
        self.assertEqual(animes[0]["episode_count"], 3)

        eps = await self.db.get_episodes(a1)
        self.assertEqual([e["episode_number"] for e in eps], [1, 2, 3])

        # Non-VIP search must NOT return 18+ content
        res_non_vip = await self.db.search_media("Secret", include_18plus=False)
        self.assertEqual(len(res_non_vip), 0)

        # VIP search DOES return 18+ content
        res_vip = await self.db.search_media("Secret", include_18plus=True)
        self.assertEqual(len(res_vip), 1)

    async def test_vip_plans_gift_promo_and_mandatory_sub_bypass(self) -> None:
        plans = await self.db.get_vip_plans()
        self.assertEqual([p["days"] for p in plans], [7, 30, 90])

        await self.db.update_vip_plan_price("week1", 20000)
        p_week = await self.db.get_vip_plan("week1")
        self.assertEqual(p_week["price_uzs"], 20000)

        await self.db.upsert_user(12345, "tester", "Test User")
        await self.db.add_channel("@testchan", "Test Channel", "https://t.me/testchan")

        # Non-VIP is blocked by mandatory subscription
        ok, missing = await check_mandatory_subscriptions(DummyBot(), self.db, self.config, 12345)
        self.assertFalse(ok)
        self.assertEqual(len(missing), 1)

        # Gift VIP -> bypasses mandatory subscription and gains 18+ access
        await self.db.grant_vip(12345, 7)
        self.assertTrue(await is_vip_or_privileged(self.db, self.config, 12345))
        ok_vip, missing_vip = await check_mandatory_subscriptions(DummyBot(), self.db, self.config, 12345)
        self.assertTrue(ok_vip)
        self.assertEqual(missing_vip, [])

        # Revoke VIP -> loses VIP
        await self.db.revoke_vip(12345)
        self.assertFalse(await is_vip_or_privileged(self.db, self.config, 12345))

        # Promo code restores VIP
        await self.db.create_promo_code("GIFT30", 30, 5)
        redeemed, _, until = await self.db.redeem_promo_code(12345, "gift30")
        self.assertTrue(redeemed)
        self.assertIsNotNone(until)
        self.assertTrue(await self.db.is_user_vip(12345))

    async def test_webapp_init_data_verification(self) -> None:
        token = "999999:TEST_TOKEN"
        user_json = json.dumps({"id": 555111, "first_name": "Ali", "username": "ali_uz"})
        fields = {
            "auth_date": str(int(time.time())),
            "query_id": "AAEAAAE",
            "user": user_json,
        }
        check_str = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
        secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        fields["hash"] = hmac.new(secret, check_str.encode(), hashlib.sha256).hexdigest()
        init_data = urlencode(fields)

        parsed = verify_telegram_init_data(init_data, token)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["id"], 555111)

        # Tampered token fails
        self.assertIsNone(verify_telegram_init_data(init_data, "999999:WRONG"))

    async def test_non_vip_blocked_from_18plus_webapp_endpoints(self) -> None:
        media_id = await self.db.create_media("X18", "vip18_movie", "VIP Only", "", "", "", "", 999)
        await self.db.add_episode(media_id, "vid_x18")
        await self.db.set_setting("mandatory_sub_enabled", "0")

        token = "999999:TEST_TOKEN"
        cfg = Config(bot_token=token, owner_id=999, db_path=self.db_path, web_port=8080)
        handler = WebAppHandler(DummyBot(), self.db, cfg)

        def make_init_data(uid: int) -> str:
            fields = {
                "auth_date": str(int(time.time())),
                "user": json.dumps({"id": uid, "first_name": "User"}),
            }
            check_str = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
            secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
            fields["hash"] = hmac.new(secret, check_str.encode(), hashlib.sha256).hexdigest()
            return urlencode(fields)

        non_vip_headers = {"X-Telegram-Init-Data": make_init_data(77777)}

        # Catalog for 18+ must be locked for non-VIP
        req_cat = make_mocked_request("GET", "/api/catalog?category=vip18_movie", headers=non_vip_headers)
        resp_cat = await handler.api_catalog(req_cat)
        self.assertEqual(json.loads(resp_cat.text)["locked"], True)
        self.assertEqual(json.loads(resp_cat.text)["items"], [])

        # Detail for 18+ must return 403 for non-VIP
        req_det = make_mocked_request(
            "GET",
            f"/api/media/{media_id}",
            headers=non_vip_headers,
            match_info={"media_id": str(media_id)},
        )
        resp_det = await handler.api_media_detail(req_det)
        self.assertEqual(resp_det.status, 403)

        # Grant VIP -> now catalog unlocks and detail returns 200
        await self.db.grant_vip(77777, 7)
        resp_cat_vip = await handler.api_catalog(req_cat)
        self.assertEqual(json.loads(resp_cat_vip.text)["locked"], False)
        self.assertEqual(len(json.loads(resp_cat_vip.text)["items"]), 1)
        resp_det_vip = await handler.api_media_detail(req_det)
        self.assertEqual(resp_det_vip.status, 200)


if __name__ == "__main__":
    unittest.main()
