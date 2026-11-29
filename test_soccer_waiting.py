#!/usr/bin/env python3
"""Normal fixture gaps do not demote soccer or masquerade as broken collection."""
import datetime as dt
import unittest

import control_center as C
import production as P
import sandbox_track as T

NOW=dt.datetime(2026,11,1,12,tzinfo=dt.timezone.utc)
OLD=(NOW-dt.timedelta(days=90)).isoformat()


class SoccerWaiting(unittest.TestCase):
    def test_all_soccer_scopes_keep_their_stage_between_windows(self):
        for sport in ('soccer','soccer_o15','soccer_o15_cup','soccer_o15_intl','soccer_team1_intl'):
            self.assertIsNone(T.demote_reason({'quotes':[]},'demo',sport,{'promoted_at':OLD},{'n':0},NOW))
            key='demo|'+sport
            self.assertEqual(P.pair_health(key,[],0,{key:{}},now=NOW),('ok','waiting for qualifying fixtures'))

    def test_other_sports_idle_only_when_the_rule_had_matches_and_production_took_none(self):
        pair={'promoted_at':OLD}
        # no qualifying match in the window: the clock does not run (2026-11-28, Olu)
        self.assertIsNone(T.demote_reason({'quotes':[]},'demo','cricket',pair,{'n':0},NOW))
        recent=(NOW-dt.timedelta(days=3)).isoformat()
        old_last, old_live = T._last_logged, T.live_last
        try:
            T._last_logged=lambda d,n,s,since: recent            # its rule logged a match in the window
            T.live_last=lambda key,since,path=None: OLD           # Production took no live bet since promotion
            self.assertIn('no live bet in 21 days',T.demote_reason({'quotes':[]},'demo','cricket',pair,{'n':0},NOW))
            T.live_last=lambda key,since,path=None: recent        # Production bet on it inside the window
            self.assertIsNone(T.demote_reason({'quotes':[]},'demo','cricket',pair,{'n':0},NOW))
            # a soccer rule is never idle-demoted, quiet or not (Bundesliga over 3.5, Serie A over 2.5)
            T.live_last=lambda key,since,path=None: OLD
            self.assertIsNone(T.demote_reason({'quotes':[]},'demo','soccer_u35',pair,{'n':0},NOW))
        finally:
            T._last_logged, T.live_last = old_last, old_live

    def test_poor_soccer_performance_still_demotes(self):
        reason=T.demote_reason({'quotes':[]},'demo','soccer_o15_intl',{'promoted_at':OLD},{'n':100,'z':-2},NOW)
        self.assertIn('behind the price',reason)

    def model(self, read_at=NOW, **over):
        key='team1_form_l5|soccer_team1_intl'
        d={'quotes':[],'coverage':{},'meta':{'updated':NOW.isoformat(),'lane_reads':{'soccer_team1_intl':read_at.isoformat()}}}
        st={'pairs':{key:{'stage':'production','promoted_at':OLD,'ready_at':OLD}}}
        return C.model(d,st,{'leads':{},'pairs':{key:{}}},NOW,closes={},**over)

    def test_healthy_collection_without_picks_does_not_raise_attention(self):
        m=self.model()
        self.assertEqual([i for i in m['attention'] if i.get('area')=='soccer'],[])
        soccer=next(a for a in m['areas'] if a['key']=='soccer')
        self.assertEqual(soccer['status'],'healthy')

    def test_stale_collection_still_shows_a_fault(self):
        m=self.model(NOW-dt.timedelta(hours=8))
        self.assertEqual(next(a for a in m['areas'] if a['key']=='soccer')['status'],'stale')

    def test_feed_membership_routes_and_late_leads_are_still_checked(self):
        key='demo|soccer_o15_intl'
        self.assertEqual(P.pair_health(key,[],0,{},now=NOW)[0],'bad')
        self.assertEqual(P.pair_health(key,[],0,{key:{}},now=NOW,routing={'problem':'missing market'})[0],'bad')
        timing={'late':[{'match':'Alpha v Beta','headline':'Over 1.5','minutes':26}]}
        self.assertEqual(P.pair_health(key,[],0,{key:{}},now=NOW,timing=timing)[0],'bad')


if __name__=='__main__':
    unittest.main()
