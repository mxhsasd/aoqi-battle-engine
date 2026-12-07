package mmo.interfaces.formation
{
   import com.adobe.utils.StringUtil;
   import mmo.interfaces.ServiceContainer;
   import mmo.interfaces.ideal.pet.IIdealPetService;
   import mmo.interfaces.leaguerent.ILeagueRentService;
   import mmo.interfaces.pet.data.IPetDataService;
   import mmo.interfaces.pet.data.IPetDictionaryDataService;
   import mmo.interfaces.pet.data.PetBriefInfo;
   import mmo.interfaces.pet.data.PetDictionaryDataItem;
   import mmo.interfaces.rentpet.IRentPetService;
   import mmo.interfaces.rentpet.RentPetInfo;
   import mmo.interfaces.rentpet.SystemRentPetType;
   
   public class FormationBase
   {
      
      private static const FORMATION_SVC:IFormationService = ServiceContainer.getService(IFormationService);
      
      public static const TRANSFORM_OPEN:Boolean = true;
       
      
      protected var _id:int;
      
      protected var _ps:String;
      
      protected var _petArray:Array;
      
      protected var _extraArray:Array;
      
      protected var _formationPetArray:Array;
      
      protected var _heroSkill:int;
      
      protected var _psychicsSkill:int;
      
      protected var _affixAttributeId:int;
      
      protected var _transformSkillInfo:TransformSkillInfo;
      
      protected var _attrMap:Object;
      
      protected var _selfTransformSkillInfo:TransformSkillInfo;
      
      protected const OTHER_FORMATION:String = "other_formation";
      
      protected const MY_FORMATION:String = "my_formation";
      
      private var _type_:String = "other_formation";
      
      private var _summonedPetPos:Array;
      
      private var _normalPetPos:Array;
      
      public function FormationBase()
      {
         this._extraArray = [];
         this._attrMap = {};
         this._summonedPetPos = [FormationPos.DISABLE_POS];
         this._normalPetPos = [FormationPos.ENABLE_POS];
         super();
      }
      
      private static function get leagueRentService() : ILeagueRentService
      {
         return ServiceContainer.getService(ILeagueRentService);
      }
      
      public static function create(param1:Object) : FormationBase
      {
         var _loc3_:Object = null;
         var _loc2_:FormationBase = new FormationBase();
         _loc2_._id = getValue(["id","formationId"],param1);
         _loc2_._ps = getValue(["ps","formationPs"],param1);
         var _loc4_:Array = getValue(["pets","cl","petArray"],param1);
         if(Boolean(_loc4_) && _loc4_.length > 0)
         {
            _loc4_ = separatelyParsePetArr(_loc4_);
         }
         _loc2_._petArray = _loc4_;
         _loc3_ = getValue(["heroSkill","hs"],param1);
         _loc2_._heroSkill = _loc3_ == null ? 0 : int(_loc3_);
         _loc3_ = getValue(["psychicsSkill","pcs"],param1);
         _loc2_._psychicsSkill = _loc3_ == null ? 0 : int(_loc3_);
         _loc3_ = getValue(["transformSkill","tsd"],param1);
         if(_loc3_ is String)
         {
            _loc2_._transformSkillInfo = TransformSkillInfo.parseStr(_loc3_ as String,_loc2_,[0,1]);
            _loc2_._selfTransformSkillInfo = TransformSkillInfo.parseStr(_loc3_ as String,_loc2_,[2]);
         }
         else
         {
            _loc2_._transformSkillInfo = TransformSkillInfo.parse(_loc3_,_loc2_);
            _loc2_._selfTransformSkillInfo = TransformSkillInfo.parse("",_loc2_);
         }
         _loc2_.transformEffect();
         _loc3_ = getValue(["addpi"],param1);
         _loc2_._affixAttributeId = _loc3_ == null ? 0 : int(_loc3_);
         return _loc2_;
      }
      
      public static function separatelyParsePetArr(param1:Array) : Array
      {
         var service:IIdealPetService;
         var result:Array;
         var i:int;
         var info:Object = null;
         var pet:Object = null;
         var prop:String = null;
         var data:Array = param1;
         var isIllegal:Boolean = Boolean(data.some(function(param1:Object, ... rest):Boolean
         {
            return !param1.hasOwnProperty("strengthenId");
         }));
         if(isIllegal)
         {
            return data;
         }
         service = ServiceContainer.getService(IIdealPetService);
         result = [];
         i = 0;
         while(i < data.length)
         {
            info = data[i];
            if(info.hasOwnProperty("strengthenId"))
            {
               pet = service.getFormationPetInfoObject(info["r"],info["strengthenId"]);
               for(prop in info)
               {
                  pet[prop] = info[prop];
               }
               if(info.hasOwnProperty("maxHp"))
               {
                  pet["mhp"] = info["maxHp"];
               }
               result.push(pet);
            }
            i++;
         }
         return result;
      }
      
      public static function modifiyPs(param1:FormationBase, param2:String, param3:Boolean = false) : void
      {
         if(param1 is Formation)
         {
            Formation(param1).ps = param2;
         }
         else
         {
            param1._ps = param2;
         }
         if(param3)
         {
            fixFormation(param1,null,false);
         }
      }
      
      protected static function getValue(param1:Array, param2:Object) : *
      {
         var _loc3_:String = null;
         for each(_loc3_ in param1)
         {
            if(param2.hasOwnProperty(_loc3_))
            {
               return param2[_loc3_];
            }
         }
         return null;
      }
      
      public static function getPetFromArray(param1:int, param2:Array) : Object
      {
         var _loc3_:Object = null;
         param1 = petSeriesId2PetId(param1);
         var _loc4_:Object = null;
         var _loc5_:Object = null;
         var _loc6_:int = 0;
         while(_loc6_ < param2.length)
         {
            _loc3_ = param2[_loc6_];
            if(_loc3_ != null)
            {
               if(Boolean(_loc3_.hasOwnProperty("info")) && _loc3_.info != null)
               {
                  _loc3_ = _loc3_.info;
               }
               if(param1 == _loc3_.id)
               {
                  return _loc3_;
               }
               if((_loc4_ = getSummonedPetById(param1,_loc3_)) != null)
               {
                  return _loc4_;
               }
               if((_loc5_ = getCarriedPetById(param1,_loc3_)) != null)
               {
                  return _loc5_;
               }
            }
            _loc6_++;
         }
         return null;
      }
      
      public static function filterPetOnFormation(param1:Array) : Array
      {
         var petSeries:Array = param1;
         return petSeries.filter(function(param1:int, ... rest):Boolean
         {
            return param1 > 0;
         });
      }
      
      public static function parse2FormationPetInfo(param1:Object) : FormationPetInfo
      {
         var _loc2_:FormationPetInfo = null;
         if(param1 == null)
         {
            return null;
         }
         if(param1 is FormationPetInfo)
         {
            _loc2_ = param1 as FormationPetInfo;
         }
         else if(param1 is PetBriefInfo)
         {
            _loc2_ = FormationPetInfo.petBriefInfo2FormationPetInfo(param1 as PetBriefInfo);
         }
         else
         {
            _loc2_ = FormationPetInfo.parseInfo(param1);
         }
         return _loc2_;
      }
      
      public static function attrEqual(param1:int, param2:int) : Boolean
      {
         return FORMATION_SVC.attrEqual(param1,param2);
      }
      
      public static function parse2FormationPetInfoArr(param1:Array) : Array
      {
         var summoner:Array = null;
         var petMap:Object = null;
         var petArr:Array = param1;
         summoner = [];
         petMap = {};
         var nPetArr:Array = petArr.filter(function(param1:Object, ... rest):Boolean
         {
            return param1 != null;
         }).map(function(param1:Object, ... rest):FormationPetInfo
         {
            var _loc3_:* = parse2FormationPetInfo(param1);
            if(_loc3_.summonedPetId > 0 && _loc3_.summonedPetFormationPetInfo == null)
            {
               if(petMap.hasOwnProperty(_loc3_.summonedPetId.toString()))
               {
                  _loc3_.summonedPetFormationPetInfo = petMap[_loc3_.summonedPetId];
               }
               else
               {
                  summoner.push(_loc3_);
               }
            }
            petMap[_loc3_.id] = _loc3_;
            return _loc3_;
         });
         var i:int = 0;
         while(i < summoner.length)
         {
            if(petMap.hasOwnProperty(summoner[i].summonedPetId.toString()))
            {
               summoner[i].summonedPetFormationPetInfo = petMap[summoner[i].summonedPetId];
            }
            i++;
         }
         return nPetArr;
      }
      
      public static function fixFormation(param1:*, param2:Array = null, param3:Boolean = false, param4:Boolean = false, param5:Function = null) : void
      {
         var _loc6_:Array = null;
         var _loc7_:FormationBase = null;
         if(Boolean(param2))
         {
            param2 = parse2FormationPetInfoArr(param2);
         }
         if(param1 is Array)
         {
            _loc6_ = param1;
         }
         else
         {
            _loc6_ = [param1];
         }
         for each(_loc7_ in _loc6_)
         {
            param2 = param2 == null ? (_loc7_.petArray == null ? null : parse2FormationPetInfoArr(_loc7_.petArray.concat(_loc7_.extraArray))) : param2;
            if(param2 == null)
            {
               throw new Error("must has petArr");
            }
            fixCapacity(_loc7_,param2);
            fixPos(_loc7_,param2,param4,param5);
            fixSummon(_loc7_,param2,param3,param5);
            fixSkill(_loc7_,param2);
         }
      }
      
      public static function petSeriesId2PetId(param1:int) : int
      {
         if(param1 < -10)
         {
            return (param1 + 10) * -1;
         }
         return param1;
      }
      
      public static function extPoint2PetSeriesId(param1:int) : int
      {
         return -1 * (param1 + 10);
      }
      
      private static function fixCapacity(param1:FormationBase, param2:Array) : void
      {
         var _loc7_:FormationPetInfo = null;
         var _loc3_:FormationDefine = FORMATION_SVC.getFormationDefine(param1.id);
         var _loc4_:Array = param1.getPetSeries();
         var _loc5_:int = 0;
         var _loc6_:int = 0;
         while(_loc6_ < _loc4_.length)
         {
            _loc7_ = FormationBase.getPetFromArray(_loc4_[_loc6_],param2) as FormationPetInfo;
            if(!(_loc7_ == null || _loc7_.isSummonedPet() || param1.getExtraPet(_loc4_[_loc6_]) != null))
            {
               if(_loc5_ >= _loc3_.normalPetLimit)
               {
                  _loc4_[_loc6_] = _loc3_.getPos(_loc6_).pos;
               }
               else
               {
                  _loc5_++;
               }
            }
            _loc6_++;
         }
         _loc4_.join("#") != param1._ps && param1.afterPsChange();
         param1._ps = _loc4_.join("#");
      }
      
      private static function fixPos(param1:FormationBase, param2:Array, param3:Boolean, param4:Function = null) : void
      {
         var petT:FormationPetInfo = null;
         var curPos:FormationPos = null;
         var formation:FormationBase = param1;
         var petArr:Array = param2;
         var fixIllegalPos:Boolean = param3;
         var summonChecker:Function = param4;
         var formationDefine:FormationDefine = FORMATION_SVC.getFormationDefine(formation.id);
         var psArr:Array = formation.getPetSeries();
         var petDDS:IPetDictionaryDataService = ServiceContainer.getService(IPetDictionaryDataService);
         var petOnFormation:Array = formation.getPetOnFormation().map(function(param1:int, ... rest):FormationPetInfo
         {
            return FormationBase.getPetFromArray(param1,petArr) as FormationPetInfo;
         });
         var curSummonedPet:Array = petOnFormation.filter(function(param1:FormationPetInfo, ... rest):Boolean
         {
            return param1 != null && param1.isSummoner();
         }).map(function(param1:FormationPetInfo, ... rest):int
         {
            return param1.summonedPetFormationPetInfo.id;
         });
         var j:int = 0;
         while(j < psArr.length)
         {
            petT = FormationBase.getPetFromArray(psArr[j],petArr) as FormationPetInfo;
            if(petT == null)
            {
               psArr[j] = formationDefine.getPos(j).pos;
            }
            else if(fixIllegalPos)
            {
               curPos = formationDefine.getPos(j);
               if(curSummonedPet.indexOf(psArr[j]) >= 0)
               {
                  if(formation._summonedPetPos.indexOf(curPos) < 0 && !formationDefine.summoneeOccupied && !petDDS.getDataItemByRaceId(petT.raceId).isLargePet())
                  {
                     psArr[j] = formationDefine.getPos(j).pos;
                  }
                  else if(summonChecker != null && !summonChecker.apply(null,[FormationBase.getPetFromArray(petT.summonerId,petArr),petT]))
                  {
                     psArr[j] = formationDefine.getPos(j).pos;
                  }
               }
               if(!petT.isSummonedPet() && formation._normalPetPos.indexOf(curPos) < 0)
               {
                  if(petDDS.getDataItemByRaceId(petT.raceId).isLargePet())
                  {
                     fixLargetPet(petT,psArr,formationDefine);
                  }
                  else
                  {
                     psArr[j] = formationDefine.getPos(j).pos;
                  }
               }
            }
            j++;
         }
         psArr.join("#") != formation._ps && formation.afterPsChange();
         formation._ps = psArr.join("#");
      }
      
      private static function fixLargetPet(param1:FormationPetInfo, param2:Array, param3:FormationDefine) : void
      {
         var _loc6_:int = 0;
         var _loc4_:Array = [param1.id,extPoint2PetSeriesId(param1.id)];
         var _loc5_:Boolean = true;
         _loc6_ = 0;
         while(_loc6_ < param2.length)
         {
            if(_loc4_.indexOf(param2[_loc6_]) >= 0 && param3.isOnFormation(_loc6_))
            {
               _loc5_ = false;
               break;
            }
            _loc6_++;
         }
         if(_loc5_)
         {
            _loc6_ = 0;
            while(_loc6_ < param2.length)
            {
               if(_loc4_.indexOf(param2[_loc6_]) >= 0)
               {
                  param2[_loc6_] = param3.getPos(_loc6_).pos;
               }
               _loc6_++;
            }
         }
      }
      
      private static function fixSummon(param1:FormationBase, param2:Array, param3:Boolean = false, param4:Function = null) : void
      {
         var _loc8_:FormationPetInfo = null;
         var _loc9_:Array = null;
         var _loc10_:Boolean = false;
         var _loc11_:int = 0;
         var _loc12_:int = 0;
         var _loc13_:FormationPetInfo = null;
         var _loc14_:FormationPetInfo = null;
         var _loc15_:FormationPetInfo = null;
         var _loc5_:FormationDefine = FORMATION_SVC.getFormationDefine(param1.id);
         var _loc6_:Array = param1.getPetSeries();
         var _loc7_:Array = [];
         for each(_loc8_ in param2)
         {
            if(_loc8_.isSummoner())
            {
               if(param4 == null || Boolean(param4.apply(null,[_loc8_,_loc8_.summonedPetFormationPetInfo])))
               {
                  _loc7_.push(_loc8_.id);
               }
            }
         }
         _loc9_ = [];
         _loc10_ = false;
         _loc12_ = 0;
         while(_loc12_ < _loc6_.length)
         {
            if(_loc6_[_loc12_] > 0)
            {
               _loc13_ = FormationBase.getPetFromArray(_loc6_[_loc12_],param2) as FormationPetInfo;
               if(_loc13_.isSummonedPet())
               {
                  _loc11_ = _loc13_.summonerId;
                  if(_loc7_.indexOf(_loc11_) >= 0)
                  {
                     if(_loc10_ || _loc6_.indexOf(_loc11_) < 0)
                     {
                        _loc6_[_loc12_] = _loc5_.isOnFormation(_loc12_) ? 0 : -1;
                     }
                     else
                     {
                        _loc10_ = true;
                        _loc14_ = FormationBase.getPetFromArray(_loc11_,param2) as FormationPetInfo;
                        _loc14_.summonedPetFormationPetInfo = _loc13_;
                        _loc14_.summonedPetId = _loc13_.id;
                     }
                  }
                  else
                  {
                     _loc6_[_loc12_] = _loc5_.isOnFormation(_loc12_) ? 0 : -1;
                  }
               }
               else if(_loc13_.isSummoner())
               {
                  if(param4 == null || Boolean(param4.apply(null,[_loc13_,_loc13_.summonedPetFormationPetInfo])))
                  {
                     _loc9_.push(_loc13_);
                  }
               }
            }
            _loc12_++;
         }
         if(!_loc10_ && _loc7_.length > 0 && param3)
         {
            _loc11_ = int(_loc7_.shift());
            if(putSummoner(_loc5_,param1,_loc6_,_loc11_))
            {
               _loc9_.push(FormationBase.getPetFromArray(_loc11_,param2));
            }
         }
         if(!_loc10_ && _loc9_.length > 0)
         {
            _loc15_ = _loc9_.shift();
            putSummonedPet(_loc5_,param1,_loc6_,_loc15_.summonedPetFormationPetInfo.id);
         }
         _loc6_.join("#") != param1._ps && param1.afterPsChange();
         param1._ps = _loc6_.join("#");
      }
      
      private static function putSummoner(param1:FormationDefine, param2:FormationBase, param3:Array, param4:int) : Boolean
      {
         var _loc6_:FormationPos = null;
         var _loc5_:int = 0;
         while(_loc5_ < param3.length)
         {
            _loc6_ = param1.getPos(_loc5_);
            if(param2._normalPetPos.indexOf(_loc6_) >= 0 && param2.getPetIdOnLoca(_loc5_) <= 0)
            {
               param3[_loc5_] = param4;
               return true;
            }
            _loc5_++;
         }
         return false;
      }
      
      private static function putSummonedPet(param1:FormationDefine, param2:FormationBase, param3:Array, param4:int) : void
      {
         var _loc6_:FormationPos = null;
         var _loc5_:int = param3.length - 1;
         while(_loc5_ >= 0)
         {
            _loc6_ = param1.getPos(_loc5_);
            if((param2._summonedPetPos.indexOf(_loc6_) >= 0 || param1.summoneeOccupied) && param2.getPetIdOnLoca(_loc5_) <= 0)
            {
               param3[_loc5_] = param4;
               param2.resetTransformSkill();
               break;
            }
            _loc5_--;
         }
      }
      
      public static function fixSkill(param1:FormationBase, param2:Array) : void
      {
         var _loc7_:int = 0;
         var _loc8_:Object = null;
         var _loc9_:int = 0;
         var _loc3_:Array = [];
         var _loc4_:Array = [];
         var _loc5_:Array = [];
         var _loc6_:Array = param1.getPetOnFormation();
         for each(_loc7_ in _loc6_)
         {
            _loc8_ = getPetFromArray(_loc7_,param2);
            if(!(_loc8_ is FormationPetInfo))
            {
               _loc8_ = parse2FormationPetInfo(_loc8_);
            }
            _loc8_.heroSkill > 0 && _loc3_.push(_loc8_.heroSkill);
            _loc8_.psychicsSkill > 0 && _loc4_.push(_loc8_.psychicsSkill);
            _loc8_.transformSkill > 0 && _loc5_.push(_loc8_.transformSkill);
         }
         if(_loc3_.indexOf(param1.heroSkill) < 0)
         {
            param1._heroSkill = _loc3_.length <= 0 ? -1 : int(FORMATION_SVC.getDefaultHeroSkillId(param1.ps,param2));
         }
         if(_loc4_.indexOf(param1.psychicsSkill) < 0)
         {
            param1._psychicsSkill = _loc4_.length <= 0 ? -1 : int(FORMATION_SVC.getDefaultPsychicsSkillId(param1.ps,param2));
         }
         if(param1.canSelfTransformSkillEffect && _loc5_.indexOf(param1.selfTransformSkillInfo.transformSkill) < 0)
         {
            param1.resetSelfTransformSkill();
         }
         if((param1.transformSkill > 0 || _loc5_.length > 0) && _loc5_.indexOf(param1.transformSkill) < 0)
         {
            _loc9_ = _loc5_.length <= 0 ? -1 : int(FORMATION_SVC.getDefaultTransformSkillId(param1,param2));
            if(_loc9_ > 0)
            {
               param1._transformSkillInfo = new TransformSkillInfo(-1,_loc9_);
               param1.afterTransformSkillChange();
            }
            else
            {
               param1.resetTransformSkill();
            }
         }
         if(param1.canTransformSkillEffect)
         {
            if(param1._transformSkillInfo.transformer > 0)
            {
               !param1.petIsInFormation(param1._transformSkillInfo.transformer) && param1.resetTransformSkill();
            }
            else
            {
               param1._transformSkillInfo.amendmentTransformer(param1,param2);
               param1.transformEffect();
            }
         }
      }
      
      private static function getSummonedPetById(param1:int, param2:Object) : Object
      {
         var _loc3_:PetBriefInfo = null;
         var _loc4_:FormationPetInfo = null;
         if(param2 is PetBriefInfo)
         {
            _loc3_ = param2 as PetBriefInfo;
            if(_loc3_ != null && _loc3_.summonedPetBriefInfo != null && _loc3_.summonedPetBriefInfo.id == param1)
            {
               return _loc3_.summonedPetBriefInfo;
            }
         }
         else
         {
            _loc4_ = parse2FormationPetInfo(param2);
            if(_loc4_ != null && _loc4_.summonedPetFormationPetInfo != null && _loc4_.summonedPetFormationPetInfo.id == param1)
            {
               return _loc4_.summonedPetFormationPetInfo;
            }
         }
         return null;
      }
      
      private static function getCarriedPetById(param1:int, param2:Object) : Object
      {
         var _loc3_:PetBriefInfo = null;
         var _loc4_:FormationPetInfo = null;
         if(param2 is PetBriefInfo)
         {
            _loc3_ = param2 as PetBriefInfo;
            if(_loc3_ != null && _loc3_.carriedPetBriefInfo != null && _loc3_.carriedPetBriefInfo.id == param1)
            {
               return _loc3_.carriedPetBriefInfo;
            }
         }
         else
         {
            _loc4_ = parse2FormationPetInfo(param2);
            if(_loc4_ != null && _loc4_.carriedFormationPetInfo != null && _loc4_.carriedFormationPetInfo.id == param1)
            {
               return _loc4_.carriedFormationPetInfo;
            }
         }
         return null;
      }
      
      private static function checkIsPetCanTransfer2FomationPetInfo(param1:Object) : Boolean
      {
         return true;
      }
      
      private static function isRentPet(param1:int) : Boolean
      {
         var _loc3_:PetBriefInfo = null;
         if(leagueRentService.isRentPet(param1))
         {
            return true;
         }
         var _loc2_:IRentPetService = ServiceContainer.getService(IRentPetService);
         if(_loc2_.getRentPetInfo() != null)
         {
            _loc3_ = _loc2_.getRentPetInfo().getBriefInfo();
            if(_loc3_.id == param1)
            {
               return true;
            }
         }
         return false;
      }
      
      public static function getPetBriefInfo(param1:int, param2:Boolean = true, param3:SystemRentPetType = null) : PetBriefInfo
      {
         var _loc7_:RentPetInfo = null;
         if(leagueRentService.wasRentPet(param1))
         {
            return param2 && (param3 == null || param3 == SystemRentPetType.ALL) ? leagueRentService.getRentPetById(param1) : null;
         }
         var _loc4_:IPetDataService = ServiceContainer.getService(IPetDataService) as IPetDataService;
         var _loc5_:PetBriefInfo = _loc4_.getMyPetByPetId(param1,param2,true);
         var _loc6_:IRentPetService = ServiceContainer.getService(IRentPetService);
         if(_loc5_ != null)
         {
            if(_loc5_.isRentPet)
            {
               param3 = param3 == null ? SystemRentPetType.ALL : param3;
               if(param3 != SystemRentPetType.ALL && _loc6_.getSystemPetById(_loc5_.id).type != param3)
               {
                  return null;
               }
            }
            return _loc5_;
         }
         if(param2)
         {
            _loc7_ = _loc6_.getRentPetInfo();
            if(_loc7_ != null && _loc7_.getBriefInfo().id == param1)
            {
               return _loc7_.getBriefInfo();
            }
         }
         return null;
      }
      
      public static function getMyPets(param1:int = 2, param2:Boolean = false) : Array
      {
         var _loc3_:IPetDataService = ServiceContainer.getService(IPetDataService);
         var _loc4_:Array = _loc3_.getMyPets(param1,param2);
         var _loc5_:Array = [];
         var _loc6_:int = 0;
         while(_loc6_ < _loc4_.length)
         {
            _loc5_.push(FormationPetInfo.petBriefInfo2FormationPetInfo(_loc4_[_loc6_]));
            _loc6_++;
         }
         return param2 ? _loc5_.concat(FORMATION_SVC.getLeagueRentPets()) : _loc5_;
      }
      
      public static function fixPetSummon(param1:FormationPetInfo, param2:FormationPetInfo, param3:Boolean = false) : void
      {
         param2.summonerId = param1.id;
         param2.summonerRaceId = param1.raceId;
         if(param3)
         {
            param1.summonedPetFormationPetInfo = param2;
            param1.summonedPetId = param2.id;
         }
      }
      
      public function isMyFormation() : Boolean
      {
         return this._type_ == this.MY_FORMATION;
      }
      
      final protected function set type(param1:String) : void
      {
         this._type_ = param1;
      }
      
      public function toServerObj(param1:Object = null) : Object
      {
         if(param1 == null)
         {
            param1 = {};
         }
         param1["id"] = this._id;
         param1["lv"] = 10;
         param1["ps"] = this._ps;
         param1["hs"] = this._heroSkill;
         param1["pcs"] = this._psychicsSkill;
         param1["tsd"] = this.transformSkillToString();
         param1["addpi"] = this._affixAttributeId;
         return param1;
      }
      
      public function toMonsterTeamObj(param1:Object = null) : Object
      {
         if(param1 == null)
         {
            param1 = {};
         }
         param1["id"] = this._id;
         param1["ps"] = this._ps;
         param1["pets"] = this._petArray;
         param1["heroSkill"] = this._heroSkill;
         param1["pcs"] = this._psychicsSkill;
         param1["transformSkill"] = this.transformSkillToString();
         param1["addpi"] = this._affixAttributeId;
         return param1;
      }
      
      public function toDynamic(param1:Object) : Object
      {
         var _loc3_:String = null;
         var _loc2_:Object = {
            "id":this._id,
            "ps":this._ps,
            "pets":this._petArray,
            "heroSkill":this._heroSkill,
            "psychicsSkill":this._psychicsSkill,
            "transformSkill":this._transformSkillInfo
         };
         for(_loc3_ in param1)
         {
            _loc2_[_loc3_] = param1[_loc3_];
         }
         return _loc2_;
      }
      
      public function get id() : int
      {
         return this._id;
      }
      
      public function get level() : int
      {
         return 10;
      }
      
      public function get ps() : String
      {
         return this._ps.concat();
      }
      
      public function get extraArray() : Array
      {
         return this._extraArray.concat();
      }
      
      public function get petArray() : Array
      {
         return this._petArray;
      }
      
      public function set petArray(param1:Array) : void
      {
         this._petArray = param1 == null ? null : param1.concat();
      }
      
      public function set summonedPetPos(param1:Array) : void
      {
         this._summonedPetPos = param1 == null ? [] : param1.concat();
      }
      
      public function set normalPetPos(param1:Array) : void
      {
         this._normalPetPos = param1 == null ? [] : param1.concat();
      }
      
      public function get summonedPetPos() : Array
      {
         return this._summonedPetPos.concat();
      }
      
      public function get normalPetPos() : Array
      {
         return this._normalPetPos.concat();
      }
      
      public function setExtraPets(param1:Array, param2:String = "") : FormationBase
      {
         var _loc3_:FormationBase = this.cloneBase();
         _loc3_._extraArray = param1.concat();
         if(!StringUtil.isNullOrEmpty(param2))
         {
            _loc3_._ps = param2;
         }
         return _loc3_;
      }
      
      public function setExtraPet(param1:Object, param2:String) : void
      {
         var _loc3_:int = 0;
         this._extraArray.push(param1);
         if(Boolean(param2.match(/^[0-9]$/)))
         {
            _loc3_ = parseInt(param2);
         }
         else if(param2.indexOf("FIRST") == 0)
         {
            _loc3_ = this.getFirstEmptyPos(param2.indexOf("~") == param2.length - 1);
         }
         else
         {
            if(param2.indexOf("LAST") != 0)
            {
               throw new Error("No support pos: " + param2);
            }
            _loc3_ = this.getLastEmptyPos(param2.indexOf("~") == param2.length - 1);
         }
         var _loc4_:Array = this.getPetSeries();
         _loc4_[_loc3_] = param1.id;
         this._ps = _loc4_.join("#");
      }
      
      public function getFirstEmptyPos(param1:Boolean) : int
      {
         var _loc2_:Array = this.getPetSeries();
         var _loc3_:int = 0;
         while(_loc3_ < _loc2_.length)
         {
            if(FormationPos.ENABLE_POS.match(_loc2_[_loc3_]) || param1 && FormationPos.DISABLE_POS.match(_loc2_[_loc3_]))
            {
               return _loc3_;
            }
            _loc3_++;
         }
         return -1;
      }
      
      public function getLastEmptyPos(param1:Boolean) : int
      {
         var _loc2_:Array = this.getPetSeries();
         var _loc3_:int = _loc2_.length - 1;
         while(_loc3_ >= 0)
         {
            if(FormationPos.ENABLE_POS.match(_loc2_[_loc3_]) || param1 && FormationPos.DISABLE_POS.match(_loc2_[_loc3_]))
            {
               return _loc3_;
            }
            _loc3_--;
         }
         return -1;
      }
      
      public function getFormationPetArray(param1:Boolean = true) : Array
      {
         if(param1 || this._formationPetArray == null)
         {
            this.updateFormationPetArray();
         }
         return this._formationPetArray.concat();
      }
      
      public function updateFormationPetArray() : void
      {
         var _loc2_:FormationPetInfo = null;
         var _loc4_:int = 0;
         this._formationPetArray = [];
         var _loc1_:Array = this.getPetSeries();
         var _loc3_:int = 0;
         while(_loc3_ < _loc1_.length)
         {
            _loc4_ = int(_loc1_[_loc3_]);
            if(_loc4_ > 0 && (_loc2_ = parse2FormationPetInfo(this.getPetById(_loc4_))) != null)
            {
               this._formationPetArray.push(_loc2_);
            }
            _loc3_++;
         }
      }
      
      public function get heroSkill() : int
      {
         return this._heroSkill;
      }
      
      public function get psychicsSkill() : int
      {
         return this._psychicsSkill;
      }
      
      public function get canTransformSkillEffect() : Boolean
      {
         return this._transformSkillInfo != null && this._transformSkillInfo.transformSkill > 0;
      }
      
      public function get canSelfTransformSkillEffect() : Boolean
      {
         return this._selfTransformSkillInfo != null && this._selfTransformSkillInfo.transformSkill > 0;
      }
      
      public function transformEffect() : void
      {
         FORMATION_SVC.setTransformEffect(this);
      }
      
      private function transformReset() : void
      {
         FORMATION_SVC.resetTransformEffect(this);
      }
      
      public function get transformSkill() : int
      {
         return this._transformSkillInfo == null ? -1 : this._transformSkillInfo.transformSkill;
      }
      
      public function get transformSkillInfo() : ITransformSkillInfo
      {
         return this._transformSkillInfo;
      }
      
      public function setTransformSkill(param1:int, param2:int) : void
      {
         if(this._transformSkillInfo != null && param1 == this._transformSkillInfo.transformer && this._transformSkillInfo.transformSkill == param2)
         {
            return;
         }
         this.changeTransformSkillInfo(new TransformSkillInfo(param1,param2));
         this.afterTransformSkillChange();
      }
      
      public function addTransformEffect(param1:int, param2:int, param3:Boolean = true) : void
      {
         this._transformSkillInfo.addTransformEffect(param1,param2);
         this.checkOverrideSelfTransformSkill(param1);
         if(param3)
         {
            this.transformEffect();
         }
         this.afterTransformSkillChange();
      }
      
      public function deleteTransformEffectByPetId(param1:int, param2:Boolean = true) : void
      {
         if(this._transformSkillInfo == null)
         {
            return;
         }
         this._transformSkillInfo.deleteTransformEffectByPetId(param1);
         if(param2)
         {
            this.transformEffect();
         }
         this.afterTransformSkillChange();
      }
      
      public function deleteTransformEffect(param1:int, param2:int, param3:Boolean = true) : void
      {
         this.resetTransformSkill(this._transformSkillInfo.transformer);
         this._transformSkillInfo.deleteTransformEffect(param1,param2);
         if(param3)
         {
            this.transformEffect();
         }
         this.afterTransformSkillChange();
      }
      
      public function resetTransformSkill(param1:int = -1) : void
      {
         if(this.canTransformSkillEffect)
         {
            this.transformReset();
         }
         var _loc2_:int = Boolean(this._transformSkillInfo.transformSkillDefine) && param1 > 0 ? this._transformSkillInfo.transformSkill : -1;
         this.changeTransformSkillInfo(new TransformSkillInfo(param1,_loc2_));
      }
      
      private function changeTransformSkillInfo(param1:TransformSkillInfo) : void
      {
         this.transformReset();
         this._transformSkillInfo = param1;
         this.transformEffect();
         this.afterTransformSkillChange();
      }
      
      public function get selfTransformSkillInfo() : ITransformSkillInfo
      {
         return this._selfTransformSkillInfo;
      }
      
      public function setSelfTransformSkill(param1:int = 0, param2:int = 0, param3:int = -1) : void
      {
         if(param1 <= 0)
         {
            this.resetSelfTransformSkill();
         }
         else if(param2 <= 0 || param3 < 0)
         {
            this.checkOverrideTransformSkillAttribute(param1);
            this.resetSelfTransformSkill();
         }
         else
         {
            this.transformReset();
            this.checkOverrideTransformSkillAttribute(param1);
            this._selfTransformSkillInfo = new TransformSkillInfo(param1,param2);
            this._selfTransformSkillInfo.addTransformEffect(param1,param3);
            this.transformEffect();
         }
         this.afterTransformSkillChange();
      }
      
      private function resetSelfTransformSkill() : void
      {
         this.transformReset();
         this._selfTransformSkillInfo = null;
         this.transformEffect();
      }
      
      private function checkOverrideTransformSkillAttribute(param1:int) : void
      {
         if(Boolean(this._transformSkillInfo) && this._transformSkillInfo.petHasTransformEffect(param1))
         {
            this.deleteTransformEffectByPetId(param1);
         }
      }
      
      private function checkOverrideSelfTransformSkill(param1:int) : void
      {
         if(Boolean(this._selfTransformSkillInfo) && this._selfTransformSkillInfo.petHasTransformEffect(param1))
         {
            this.setSelfTransformSkill();
         }
      }
      
      public function findEffectiveTransformSkill(param1:int) : ITransformSkillInfo
      {
         if(Boolean(this._transformSkillInfo) && this._transformSkillInfo.petHasTransformEffect(param1))
         {
            return this._transformSkillInfo;
         }
         if(Boolean(this._selfTransformSkillInfo) && this._selfTransformSkillInfo.petHasTransformEffect(param1))
         {
            return this._selfTransformSkillInfo;
         }
         return null;
      }
      
      public function get affixAttributeId() : int
      {
         return this._affixAttributeId;
      }
      
      public function set affixAttributeId(param1:int) : void
      {
         if(this._affixAttributeId == param1)
         {
            return;
         }
         this._affixAttributeId = param1;
         this.afterPsChange();
      }
      
      protected function afterPsChange() : void
      {
      }
      
      protected function afterTransformSkillChange() : void
      {
      }
      
      public function getPetSeries() : Array
      {
         return StringUtil.split2IntegerArray(this._ps,"#");
      }
      
      public function transformSkillToString() : String
      {
         var _loc1_:Array = [];
         this.canTransformSkillEffect && _loc1_.push(this._transformSkillInfo.toString());
         this.canSelfTransformSkillEffect && _loc1_.push(this._selfTransformSkillInfo.toString());
         return _loc1_.length > 0 ? _loc1_.join("$") : "";
      }
      
      public function getAttr(param1:int, param2:Boolean = true) : int
      {
         var _loc3_:int = 0;
         var _loc4_:Object = null;
         var _loc5_:IPetDictionaryDataService = null;
         var _loc6_:int = 0;
         var _loc7_:PetDictionaryDataItem = null;
         if(!this._attrMap.hasOwnProperty(param1.toString()))
         {
            _loc4_ = this.getPetById(param1);
            if(_loc4_ == null)
            {
               return 0;
            }
            _loc5_ = ServiceContainer.getService(IPetDictionaryDataService);
            _loc6_ = !!_loc4_.hasOwnProperty("fr") ? int(_loc4_["fr"]) : int(_loc4_["faceId"]);
            _loc7_ = _loc5_.getDataItemByRaceId(_loc6_);
            _loc3_ = _loc7_.attribute1 > 0 ? _loc7_.attribute1 : _loc7_.attribute2;
         }
         else
         {
            _loc3_ = int(this._attrMap[param1]);
         }
         if(isRentPet(param1) && this._attrMap[param1] < 10000)
         {
            delete this._attrMap[param1];
         }
         return !param2 ? int(_loc3_ % 10000) : _loc3_;
      }
      
      public function getAttrByPetList(param1:int, param2:Array) : int
      {
         var _loc3_:int = 0;
         var _loc4_:Object = null;
         var _loc5_:IPetDictionaryDataService = null;
         var _loc6_:int = 0;
         var _loc7_:PetDictionaryDataItem = null;
         if(!this._attrMap.hasOwnProperty(param1.toString()))
         {
            _loc4_ = getPetFromArray(param1,param2);
            if(_loc4_ == null)
            {
               return 0;
            }
            _loc5_ = ServiceContainer.getService(IPetDictionaryDataService);
            _loc6_ = !!_loc4_.hasOwnProperty("fr") ? int(_loc4_["fr"]) : int(_loc4_["faceId"]);
            _loc7_ = _loc5_.getDataItemByRaceId(_loc6_);
            _loc3_ = _loc7_.attribute1 > 0 ? _loc7_.attribute1 : _loc7_.attribute2;
         }
         else
         {
            _loc3_ = int(this._attrMap[param1]);
         }
         if(isRentPet(param1) && this._attrMap[param1] < 10000)
         {
            delete this._attrMap[param1];
         }
         return _loc3_;
      }
      
      public function resetAttr() : void
      {
         this._attrMap = {};
      }
      
      public function getPetPos(param1:int) : int
      {
         return this.getPetSeries().indexOf(param1);
      }
      
      public function cloneBase() : FormationBase
      {
         var _loc1_:FormationBase = new FormationBase();
         _loc1_._id = this._id;
         _loc1_._ps = this._ps;
         _loc1_._transformSkillInfo = this._transformSkillInfo == null ? null : this._transformSkillInfo.clone();
         _loc1_._selfTransformSkillInfo = this._selfTransformSkillInfo == null ? null : this._selfTransformSkillInfo.clone();
         _loc1_._formationPetArray = this._formationPetArray == null ? null : this._formationPetArray.concat();
         _loc1_._heroSkill = this._heroSkill;
         _loc1_._psychicsSkill = this._psychicsSkill;
         _loc1_._affixAttributeId = this._affixAttributeId;
         _loc1_.transformEffect();
         _loc1_._petArray = this._petArray == null ? null : this._petArray.concat();
         _loc1_._extraArray = this._extraArray == null ? null : this._extraArray.concat();
         return _loc1_;
      }
      
      public function setAttr(param1:int, param2:int) : void
      {
         this._attrMap[param1] = param2;
      }
      
      public function getPetIdOnLoca(param1:int) : int
      {
         var _loc2_:Array = this.getPetSeries();
         return Formation.petSeriesId2PetId(_loc2_[param1]);
      }
      
      public function locaHasPet(param1:int, param2:Boolean = true) : Boolean
      {
         var _loc4_:FormationPetInfo = null;
         var _loc3_:int = this.getPetIdOnLoca(param1);
         if(_loc3_ <= 0)
         {
            return false;
         }
         if(!param2)
         {
            _loc4_ = parse2FormationPetInfo(this.getPetById(_loc3_));
            if(_loc4_ != null && _loc4_.isSummonedPet())
            {
               return false;
            }
         }
         return true;
      }
      
      public function getPetById(param1:int) : Object
      {
         var _loc2_:Object = null;
         if(this._petArray == null)
         {
            if((_loc2_ = getPetBriefInfo(param1)) != null)
            {
               return _loc2_;
            }
         }
         else if((_loc2_ = getPetFromArray(param1,this._petArray)) != null)
         {
            return _loc2_;
         }
         return this.getExtraPet(param1);
      }
      
      public function petIsInFormation(param1:int) : Boolean
      {
         if(param1 <= 0)
         {
            return false;
         }
         var _loc2_:Array = this.getPetSeries();
         var _loc3_:int = 0;
         while(_loc3_ < _loc2_.length)
         {
            if(_loc2_[_loc3_] == param1)
            {
               return true;
            }
            _loc3_++;
         }
         return false;
      }
      
      public function petIsInFormationByRaceId(param1:int) : Boolean
      {
         var _loc3_:FormationPetInfo = null;
         var _loc2_:Array = this.getFormationPetArray();
         for each(_loc3_ in _loc2_)
         {
            if(_loc3_.raceId == param1)
            {
               return true;
            }
         }
         return false;
      }
      
      public function getPetOnFormation() : Array
      {
         return filterPetOnFormation(this.getPetSeries());
      }
      
      public function getExtraPet(param1:int) : Object
      {
         var _loc5_:Object = null;
         var _loc2_:Object = null;
         var _loc3_:Object = null;
         var _loc4_:int = 0;
         while(_loc4_ < this._extraArray.length)
         {
            _loc5_ = this._extraArray[_loc4_];
            if(Boolean(_loc5_.hasOwnProperty("info")) && _loc5_.info != null)
            {
               _loc5_ = _loc5_.info;
            }
            if(param1 == _loc5_.id)
            {
               return _loc5_;
            }
            if((_loc2_ = getSummonedPetById(param1,_loc5_)) != null)
            {
               return _loc2_;
            }
            if((_loc3_ = getCarriedPetById(param1,_loc5_)) != null)
            {
               return _loc3_;
            }
            _loc4_++;
         }
         return null;
      }
   }
}
